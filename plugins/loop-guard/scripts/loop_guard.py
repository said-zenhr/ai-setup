#!/usr/bin/env python3
"""PostToolUse nudge against doom loops: count edits per file per session.

After LOOP_GUARD_THRESHOLD edits (default 8) to one file, and every
LOOP_GUARD_REPEAT edits after that (default 4), tell the agent to step back.
Never blocks. State: one JSON file per session in
${LOOP_GUARD_STATE_DIR:-$TMPDIR/claude-loop-guard}, holding file paths and counts only.
Self-check: python3 test_loop_guard.py
"""
import json
import os
import re
import sys
import tempfile


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    ti = data.get("tool_input") or {}
    path = ti.get("file_path") or ti.get("notebook_path")
    session = re.sub(r"[^A-Za-z0-9_-]", "_", str(data.get("session_id") or ""))
    if not path or not session:
        return
    threshold = int(os.environ.get("LOOP_GUARD_THRESHOLD") or 8)
    repeat = int(os.environ.get("LOOP_GUARD_REPEAT") or 4)
    state_dir = os.environ.get("LOOP_GUARD_STATE_DIR") or os.path.join(tempfile.gettempdir(), "claude-loop-guard")
    os.makedirs(state_dir, exist_ok=True)
    state_file = os.path.join(state_dir, session + ".json")
    try:
        with open(state_file) as f:
            counts = json.load(f)
    except (OSError, ValueError):
        counts = {}
    # ponytail: no lock; parallel edits in one session may lose a count, harmless for a nudge.
    n = counts[path] = counts.get(path, 0) + 1
    with open(state_file, "w") as f:
        json.dump(counts, f)
    if n < threshold or (n - threshold) % repeat:
        return
    msg = (f"Loop check: you edited {path} {n} times this session. Stop editing it for now. "
           "Re-read the failure, state the root cause in one sentence, and consider a different "
           "approach before you edit this file again. Small variations on the same broken approach do not converge.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))


if __name__ == "__main__":
    main()
