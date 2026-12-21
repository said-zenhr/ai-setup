#!/usr/bin/env python3
"""Self-check for loop_guard.py. Run: python3 test_loop_guard.py"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "loop_guard.py")
ENV = dict(os.environ, LOOP_GUARD_STATE_DIR=tempfile.mkdtemp(), LOOP_GUARD_THRESHOLD="8", LOOP_GUARD_REPEAT="4")


def edit(session, path, tool="Edit"):
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    payload = {"session_id": session, "tool_name": tool, "tool_input": {key: path}}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True, env=ENV)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout.strip() else None


out = [edit("s1", "/x/a.py") for _ in range(16)]
assert out[:7] == [None] * 7, "below threshold must be silent"
assert out[7] and "/x/a.py 8 times" in out[7] and "root cause" in out[7], out[7]
assert out[8:11] == [None] * 3 and "12 times" in out[11] and out[12:15] == [None] * 3 and "16 times" in out[15]
assert [edit("s1", "/x/b.py", "Write") for _ in range(7)] == [None] * 7, "files counted separately"
assert [edit("s2", "/x/a.py", "MultiEdit") for _ in range(7)] == [None] * 7, "sessions counted separately"
assert edit("s2", "/x/n.ipynb", "NotebookEdit") is None
assert edit("", "/x/a.py") is None and edit("s3", "") is None
print("OK")
