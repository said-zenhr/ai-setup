#!/usr/bin/env python3
"""Self-check for worker_stop_gate.py. Run: python3 test_worker_stop_gate.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker_stop_gate.py")
ROOT = tempfile.mkdtemp()
WORKER = os.path.join(ROOT, "repo", "wt")
NOTES = tempfile.mkdtemp()
os.makedirs(WORKER)
DONE = "All good.\n\n## Done means\n1. Hook blocks - met: test\n2. Live proof - not met: later\n"
T0 = "2020-01-01T00:00:00Z"


def bash(cmd, bg=False):
    return {"timestamp": T0, "type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": cmd, "run_in_background": bg}}]}}


def result(text):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}}


def run(entries, final=DONE, cwd=WORKER, active=False, sid=None):
    t = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    t.write("\n".join(json.dumps(e) for e in entries) + "\n")
    t.close()
    data = {"session_id": sid or uuid.uuid4().hex, "transcript_path": t.name, "cwd": cwd,
            "stop_hook_active": active, "last_assistant_message": final}
    env = dict(os.environ, WORKER_ROOT=ROOT, PR_NOTES_DIR=NOTES)
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True,
                       text=True, env=env)
    out = json.loads(p.stdout) if p.stdout.strip() else {}
    return "block" if out.get("decision") == "block" else ("warn" if out else "allow")


def main():
    old = os.path.join(NOTES, "11.md")
    open(old, "w").write("## old\n")
    os.utime(old, (0, 0))  # written before the session
    open(os.path.join(NOTES, "12.md"), "w").write("## new\n")  # written now, after T0
    sid = uuid.uuid4().hex
    cases = [
        ("not a worker cwd", run([], final="bye", cwd=tempfile.gettempdir()), "allow"),
        ("checklist present", run([bash("ls")]), "allow"),
        ("no checklist", run([bash("ls")], final="Done."), "block"),
        ("unmarked line", run([], final="## Done means\n1. Hook blocks\n"), "block"),
        ("ask turn is not final", run([bash("orca orchestration ask --question x")], final="?"), "allow"),
        ("PR touched, no new note", run([bash("gh pr comment 11 -b hi")]), "block"),
        ("PR touched, note updated", run([bash("gh pr edit 12 --add-label x")]), "allow"),
        ("PR created, number from output", run([bash("gh pr create -F b.md"),
                                                result("https://github.com/o/r/pull/11")]), "block"),
        ("long run, no wake", run([bash("gh workflow run ci.yml")]), "block"),
        ("long run, background wake", run([bash("gh workflow run ci.yml"),
                                           bash("gh run watch 5", bg=True)]), "allow"),
        ("long run, automation --by", run([bash("docker stack deploy -c x s"),
                                           bash("orca automations create --by 18:00 -p x")]), "allow"),
        ("loop cap: block 1", run([], final="x", sid=sid), "block"),
        ("loop cap: block 2", run([], final="x", sid=sid, active=True), "block"),
        ("loop cap: then allow with warning", run([], final="x", sid=sid, active=True), "warn"),
    ]
    failed = 0
    for name, got, want in cases:
        failed += got != want
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f" (got {got})"))
    print(f"{len(cases) - failed}/{len(cases)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
