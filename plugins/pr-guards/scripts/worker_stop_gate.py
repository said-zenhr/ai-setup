#!/usr/bin/env python3
"""Stop gate: an Orca worker cannot stop until its work is checked.

Acts only when cwd is under WORKER_ROOT (default ~/orca/workspaces). Blocks the
stop (decision: block) when this session:
  (a) created or changed a PR (gh pr write command, gh api write, git push) and
      PR_NOTES_DIR/<PR>.md got no new section. A PR that was only viewed or listed
      does not count;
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
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pr_tested_gate import done_means_problem  # noqa: E402

MAX_BLOCKS = 2
PR_WRITE = re.compile(r"\bgh\s+pr\s+(create|edit|comment|ready|review|merge|close|reopen)\b([^\n;|&]*)")
PR_BOOLEAN_FLAGS = {"--draft", "-d", "--fill", "-f", "--web", "-w", "--approve", "-a", "--comment", "-c",
                    "--request-changes", "-r", "--squash", "-s", "--merge", "-m", "--rebase", "--auto",
                    "--admin", "--undo", "--edit-last", "--delete-last", "--yes", "--delete-branch"}
API_WRITE = re.compile(r"\bgh\s+api\b(?=[^\n;|]*(?:\s-[fF]\b|\s--(?:raw-)?field\b|\s--input\b"
                       r"|(?:-X|--method)[\s=]*(?:POST|PATCH|PUT|DELETE)))"
                       r"(?![^\n;|]*(?:-X|--method)[\s=]*GET)[^\n;|]*?/(?:pulls|issues)/([^/\s\"']+)")
# What gh prints after a write: the PR link alone on a line, or "Pull request owner/repo#N".
WRITE_OUTPUT = re.compile(r"^\s*https://\S+/pull/(\d+)(?:#\S*)?\s*$|[Pp]ull request \S*#(\d+)", re.M)
CREATE_FAILED = re.compile(r"hook error|create failed|Blocked:|^Usage:|unknown flag", re.M)
GIT_PUSH = re.compile(r"\bgit\b[^\n;|&]*\spush\b(?![^\n;|&]*--dry-run)")
LONG_RUN = re.compile(
    r"\bgh\s+workflow\s+run\b|\bdocker\s+stack\s+deploy\b|\bdocker\s+service\s+update\b"
    r"|\brake\b[^\n]*&\s*$|\bnohup\b[^\n]*\brake\b|\bcurl\b[^\n]*/(?:jobs?|trigger|run)\b", re.M)
WAKE_AUTOMATION = re.compile(r"\borca\s+automations?\s+create\b[^\n]*--(?:by|on)\b")
ASK = re.compile(r"\borca\s+orchestration\s+(?:ask\b|send\b[^\n]*--type\s+escalation)")


def expand(p):
    return os.path.realpath(os.path.expanduser(p))


def read_transcript(path):
    """(start_ts, bash_calls[(cmd, background, tool_use_id)], results[(tool_use_id, text)], last_assistant_text)."""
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
                    calls.append((str(i.get("command", "")), bool(i.get("run_in_background")), c.get("id")))
                elif c.get("type") == "tool_result":
                    r = c.get("content")
                    if isinstance(r, list):
                        r = "\n".join(str(b.get("text", "")) for b in r if isinstance(b, dict))
                    results.append((c.get("tool_use_id"), str(r or "")))
                elif c.get("type") == "text" and e.get("type") == "assistant":
                    texts.append(c.get("text", ""))
            if texts:
                last_text = "\n".join(texts)
    return start, calls, results, last_text


def pr_argument(arguments):
    """The PR argument of a gh pr command, without flags and their values."""
    try:
        tokens = shlex.split(arguments)
    except ValueError:  # the cut at a line end can leave a quote open
        tokens = arguments.split()
    skip_value = False
    for token in tokens:
        if skip_value:
            skip_value = False
        elif token.startswith("-"):
            skip_value = "=" not in token and token not in PR_BOOLEAN_FLAGS
        else:
            return token
    return ""


def pr_numbers(argument, command):
    """PR numbers of one argument: a number, a PR link, or a shell variable set in the same command."""
    number = re.fullmatch(r"#?(\d+)", argument) or re.search(r"/pull/(\d+)", argument)
    if number:
        return {number.group(1)}
    variable = re.fullmatch(r"\$\{?(\w+)\}?", argument)
    if not variable:
        return set()
    values = re.findall(rf"\b{variable.group(1)}=[\"']?(\d+)\b", command)
    for loop in re.findall(rf"\bfor\s+{variable.group(1)}\s+in\s+([\d\s]+)", command):
        values += loop.split()
    return set(values)


def pushed_pr(cwd):
    """The PR of the branch in cwd, or an empty set when gh cannot tell."""
    try:
        found = subprocess.run(["gh", "pr", "view", "--json", "number", "--jq", ".number"], cwd=cwd,
                               capture_output=True, text=True, timeout=8).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return set()
    return {found} if found.isdigit() else set()


def changed_prs(calls, results, cwd):
    """PRs this session created or changed. A PR that it only viewed or listed is not in the set."""
    prs, pushed, created_without_number = set(), False, None
    outputs = {}
    for call_id, text in results:
        outputs.setdefault(call_id, []).append(text)
    for command, _, call_id in calls:
        command = command.replace("\\\n", " ")
        pushed = pushed or bool(GIT_PUSH.search(command))
        for number in API_WRITE.findall(command):
            prs |= pr_numbers(number, command)
        for verb, arguments in PR_WRITE.findall(command):
            found = set() if verb == "create" else pr_numbers(pr_argument(arguments), command)
            if not found:  # create, a variable, or the PR of the current branch: gh prints the number
                output = "\n".join(outputs.get(call_id, []))
                found = {a or b for a, b in WRITE_OUTPUT.findall(output)}
                if verb == "create" and not found and not CREATE_FAILED.search(output):
                    created_without_number = call_id
            pushed = pushed or not found
            prs |= found
    if pushed:
        prs |= pushed_pr(cwd)
    if not prs and created_without_number:
        # The number was cut from the output (for example `| tail -1`): use the PR link seen most after it.
        ids = [call_id for call_id, _ in results]
        later = [text for _, text in results[ids.index(created_without_number):]] if created_without_number in ids else []
        links = Counter(n for text in later for n in re.findall(r"/pull/(\d+)\b", text))
        prs = {links.most_common(1)[0][0]} if links else set()
    return prs


def problems(data):
    start, calls, results, last_text = read_transcript(data.get("transcript_path"))
    final = data.get("last_assistant_message") or last_text
    cmds = [c for c, _, _ in calls]
    out = []

    notes_dir = expand(os.environ.get("PR_NOTES_DIR", "~/.orca/bots/diya/work/pr-notes"))
    if os.path.isdir(notes_dir):
        for pr in sorted(changed_prs(calls, results, data.get("cwd") or os.getcwd())):
            note = os.path.join(notes_dir, f"{pr}.md")
            # ponytail: mtime after session start = "new section"; parse section stamps if it misfires
            if not os.path.exists(note) or (start and os.path.getmtime(note) < start):
                out.append(f"(a) You changed PR #{pr}, but {note} got no new section this session. "
                           "Append one section (format: pr-notes/README.md).")

    if any(LONG_RUN.search(c) for c in cmds):
        if not (any(bg for _, bg, _ in calls) or any(WAKE_AUTOMATION.search(c) for c in cmds)):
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
