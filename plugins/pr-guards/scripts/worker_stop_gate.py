#!/usr/bin/env python3
"""Stop gate: an Orca worker cannot stop until its work is checked.

Acts only when cwd is under WORKER_ROOT (default ~/orca/workspaces). Blocks the
stop (decision: block) when this session:
  (a) touched a PR and PR_NOTES_DIR/<PR>.md got no new section;
  (b) started a long run (gh workflow run, docker stack deploy / service update,
      background rake, curl to a job/trigger route) and created no wake
      (a run_in_background command, or `orca automations create` with --by/--on);
  (c) ended with a final message without a "Done means" checklist whose numbered
      lines are each marked met / not met. A turn that asks the coordinator
      (`orca orchestration ask` / escalation) is not a final message.
Blocks at most MAX_BLOCKS times per session, then allows with a warning, so
stop_hook_active can never loop forever.

Env: WORKER_ROOT, PR_NOTES_DIR (default ~/.orca/bots/diya/work/pr-notes; check (a)
is off when the dir is missing). Stdlib only. Self-check: python3 test_worker_stop_gate.py
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pr_tested_gate import done_means_problem  # noqa: E402

MAX_BLOCKS = 2
PR_VERB = re.compile(r"\bgh\s+pr\s+(?:create|edit|comment|ready|review|merge|close)\b")
PR_NUM = re.compile(r"\bgh\s+pr\s+\w+\s+(\d+)\b|/pull/(\d+)\b")
LONG_RUN = re.compile(
    r"\bgh\s+workflow\s+run\b|\bdocker\s+stack\s+deploy\b|\bdocker\s+service\s+update\b"
    r"|\brake\b[^\n]*&\s*$|\bnohup\b[^\n]*\brake\b|\bcurl\b[^\n]*/(?:jobs?|trigger|run)\b", re.M)
WAKE_AUTOMATION = re.compile(r"\borca\s+automations?\s+create\b[^\n]*--(?:by|on)\b")
ASK = re.compile(r"\borca\s+orchestration\s+(?:ask\b|send\b[^\n]*--type\s+escalation)")


def expand(p):
    return os.path.realpath(os.path.expanduser(p))


def read_transcript(path):
    """(start_ts, bash_calls[(cmd, background)], tool_result_texts, last_assistant_text)."""
    start, calls, results, last_text = None, [], [], ""
    try:
        f = open(path)
    except (OSError, TypeError):
        return start, calls, results, last_text
    with f:
        for raw in f:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            ts = e.get("timestamp")
            if ts and start is None:
                try:
                    start = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                except ValueError:
                    pass
            content = (e.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            texts = []
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and c.get("name") == "Bash":
                    i = c.get("input") or {}
                    calls.append((str(i.get("command", "")), bool(i.get("run_in_background"))))
                elif c.get("type") == "tool_result":
                    r = c.get("content")
                    results.append(r if isinstance(r, str) else json.dumps(r))
                elif c.get("type") == "text" and e.get("type") == "assistant":
                    texts.append(c.get("text", ""))
            if texts:
                last_text = "\n".join(texts)
    return start, calls, results, last_text


def problems(data):
    start, calls, results, last_text = read_transcript(data.get("transcript_path"))
    final = data.get("last_assistant_message") or last_text
    cmds = [c for c, _ in calls]
    out = []

    notes_dir = expand(os.environ.get("PR_NOTES_DIR", "~/.orca/bots/diya/work/pr-notes"))
    if os.path.isdir(notes_dir):
        prs = set()
        for c in cmds:
            if PR_VERB.search(c):
                prs.update(a or b for a, b in PR_NUM.findall(c))
        if any(re.search(r"\bgh\s+pr\s+create\b", c) for c in cmds):  # number is in the output
            prs.update(n for r in results if "/pull/" in r for n in re.findall(r"/pull/(\d+)\b", r))
        for pr in sorted(prs):
            note = os.path.join(notes_dir, f"{pr}.md")
            # ponytail: mtime after session start = "new section"; parse section stamps if it misfires
            if not os.path.exists(note) or (start and os.path.getmtime(note) < start):
                out.append(f"(a) PR #{pr} was touched but {note} got no new section this session. "
                           "Append one section (format: pr-notes/README.md).")

    if any(LONG_RUN.search(c) for c in cmds):
        if not (any(bg for _, bg in calls) or any(WAKE_AUTOMATION.search(c) for c in cmds)):
            out.append("(b) You started a long run but set no wake. Start a background command that "
                       "exits when the run ends, or `orca automations create ... --by <time>` / --on.")

    if not any(ASK.search(c) for c in cmds[-3:]):
        why = done_means_problem(final or "")
        if why:
            out.append(f"(c) Final message: {why}. End with:\n## Done means\n"
                       "1. <line copied from the spec> - met | not met: <evidence>")
    return out


def main():
    data = json.load(sys.stdin)
    cwd = expand(data.get("cwd") or os.getcwd())
    root = expand(os.environ.get("WORKER_ROOT", "~/orca/workspaces"))
    if not (cwd + os.sep).startswith(root + os.sep):
        sys.exit(0)
    out = problems(data)
    counter = os.path.join(tempfile.gettempdir(), f"worker_stop_gate-{data.get('session_id', 'x')}")
    if not out:
        return
    try:
        n = int(open(counter).read())
    except (OSError, ValueError):
        n = 0
    if not data.get("stop_hook_active"):
        n = 0  # a fresh stop attempt, not a retry after our block
    if n >= MAX_BLOCKS:
        print(json.dumps({"systemMessage": "worker_stop_gate: stopping with unmet checks after "
                          f"{MAX_BLOCKS} blocks: " + " | ".join(out)}))
        return
    with open(counter, "w") as f:
        f.write(str(n + 1))
    print(json.dumps({"decision": "block",
                      "reason": "Work not checked yet. Fix before you stop:\n" + "\n".join(out)}))


if __name__ == "__main__":
    main()
