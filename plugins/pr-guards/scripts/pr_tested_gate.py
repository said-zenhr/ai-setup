#!/usr/bin/env python3
"""PreToolUse gate: no pull request without a filled Tested block, on repos you list.

Blocks `gh pr create` (Bash) and GitHub MCP create_pull_request calls on listed
repos unless the PR body has a Tested block with at least two bullets, at least
one bullet that is not only specs/CI, and no unfilled <placeholders>. It also
needs a "Done means" section: numbered lines, each marked met or not met.

Repos to gate live in a local, untracked file (never commit company repo names):
  ${PR_TESTED_REPOS_FILE:-${CLAUDE_CONFIG_DIR:-~/.claude}/rules/local/pr-tested-repos.txt}
One entry per line: `owner` (every repo of that owner) or `owner/repo`. `#` starts
a comment. No file or no entries = the gate is off.

Exit 0 = allow, exit 2 = block (stderr goes to Claude). Stdlib only.
ponytail: `gh api .../pulls` and `gh pr edit --body` are not gated; add them if an agent starts using them.
Self-check: python3 test_pr_tested_gate.py
"""
import json
import os
import re
import shlex
import subprocess
import sys

TESTED_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?\**tested\**\s*:?\s*\**\s*$", re.I)
HEADING = re.compile(r"^\s*(?:#{1,6}\s+\S|\**[A-Z][\w /-]{1,40}\**:\s*$)")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(\S.*)$")
SPEC_ONLY = re.compile(r"^\**(?:specs?|rspec|tests?|ci)\b", re.I)
DONE_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?\**done[ -]means\**\s*:?\s*\**\s*$", re.I)
NUMBERED = re.compile(r"^\s*\d+[.)]\s+(\S.*)$")
MET = re.compile(r"\b(?:not met|met)\b", re.I)
PLACEHOLDER = re.compile(r"<\s*\.\.\.\s*>|<[^<>\n]*\|[^<>\n]*>")

HELP = """Blocked: this PR needs a filled Tested block and a Done means checklist.
Add to the PR body, with real results (specs alone never count as tested):

## Tested
- Env: <local | dev | preview> · sha <short> · flags <name: on/off>
- Same steps on the fix: <result>
- Specs: <file>, N examples, 0 failures (fails without the fix: yes/no)
- Real check: <browser | console | end-to-end> on <data>, result <...>
- Edge cases / flag off: <each, pass/fail>

## Done means
1. <requirement, copied word for word> - met | not met: <evidence>

Then run the same command again. Problem found: {why}"""


def gated_repos():
    """Lowercase entries from the local repo list; empty set when there is none."""
    default = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                           "rules", "local", "pr-tested-repos.txt")
    try:
        with open(os.environ.get("PR_TESTED_REPOS_FILE") or default) as f:
            lines = f.read().splitlines()
    except OSError:
        return set()
    return {l.split("#", 1)[0].strip().lower() for l in lines} - {""}


def is_gated(slug, gated):
    """slug is 'owner/repo' or 'owner' (lowercase). Unknown repo (None) is gated: fail closed."""
    if slug is None:
        return True
    owner = slug.split("/")[0]
    return owner in gated or slug in gated


def tested_problem(text):
    """Return None when text holds a valid Tested block, else the reason."""
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if TESTED_HEAD.match(l)]
    if not starts:
        return "no 'Tested' heading"
    reasons = []
    for start in starts:
        bullets = []
        for line in lines[start + 1:]:
            if HEADING.match(line) and not BULLET.match(line):
                break
            m = BULLET.match(line)
            if m:
                bullets.append(m.group(1))
        if len(bullets) < 2:
            reasons.append("Tested block has fewer than 2 bullets")
        elif all(SPEC_ONLY.match(b) for b in bullets):
            reasons.append("Tested block lists only specs/CI; add a real check")
        elif any(PLACEHOLDER.search(b) for b in bullets):
            reasons.append("Tested block still has unfilled <placeholders>")
        else:
            return None
    return reasons[0]


def done_means_problem(text):
    """None when text has a Done means section whose numbered lines are all marked met / not met."""
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if DONE_HEAD.match(l)]
    if not starts:
        return "no 'Done means' section"
    items = []
    for line in lines[starts[-1] + 1:]:
        if HEADING.match(line) and not NUMBERED.match(line):
            break
        m = NUMBERED.match(line)
        if m:
            items.append(m.group(1))
    if not items:
        return "Done means has no numbered lines"
    unmarked = [i + 1 for i, t in enumerate(items) if not MET.search(t) or PLACEHOLDER.search(t)]
    if unmarked:
        return f"Done means line(s) {unmarked} not marked met / not met"
    return None


def body_problem(text):
    return tested_problem(text) or done_means_problem(text)


def slug_of(text):
    """'owner/repo' (lowercase) from a URL, an scp-style remote, or a bare owner/repo."""
    text = (text or "").strip()
    m = re.search(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", text)
    if m:
        return f"{m.group(1)}/{m.group(2)}".lower()
    parts = text.split("/")
    return "/".join(parts[:2]).lower() if parts and parts[0] else None


def repo_slug(tokens, workdir):
    for i, t in enumerate(tokens):
        if t in ("-R", "--repo") and i + 1 < len(tokens):
            return slug_of(tokens[i + 1])
        if t.startswith("--repo="):
            return slug_of(t.split("=", 1)[1])
    try:
        url = subprocess.run(["git", "-C", workdir, "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    return slug_of(url) if url.strip() else None


def check_bash(command, cwd, gated):
    if not re.search(r"\bgh\s+pr\s+create\b", command):
        return None
    try:
        tokens = shlex.split(command, comments=False, posix=True)
    except ValueError:
        tokens = command.split()  # heredocs with odd quoting: best effort
    # Only a real `gh pr create` command, not those words inside a quoted string.
    if not any(tokens[i:i + 3] == ["gh", "pr", "create"] for i in range(len(tokens))):
        return None
    # Work dir: last `cd X` before gh, else the session cwd.
    workdir = cwd
    for i, t in enumerate(tokens[:-1]):
        if t == "cd":
            workdir = os.path.join(workdir, os.path.expanduser(tokens[i + 1]))
    if not is_gated(repo_slug(tokens, workdir), gated):
        return None
    if "--web" in tokens or "-w" in tokens:
        return None  # a human writes the body in the browser
    body = command  # covers --body "...", -b, and heredoc bodies in the command
    for i, t in enumerate(tokens):
        path = None
        if t in ("-F", "--body-file") and i + 1 < len(tokens):
            path = tokens[i + 1]
        elif t.startswith("--body-file="):
            path = t.split("=", 1)[1]
        if path and path != "-":
            try:
                with open(os.path.join(workdir, os.path.expanduser(path))) as f:
                    body += "\n" + f.read()
            except OSError:
                return f"cannot read body file {path}"
    return body_problem(body)


def check_mcp(tool_input, gated):
    owner = str(tool_input.get("owner", "")).lower()
    repo = str(tool_input.get("repo", "")).lower()
    slug = f"{owner}/{repo}" if owner and repo else (owner or None)
    if not is_gated(slug, gated):
        return None
    return body_problem(str(tool_input.get("body", "")))


def main():
    gated = gated_repos()
    if not gated:
        sys.exit(0)  # no local repo list: the gate is off
    data = json.load(sys.stdin)
    name = data.get("tool_name", "")
    tool_input = data.get("tool_input", {}) or {}
    if name == "Bash":
        why = check_bash(tool_input.get("command", ""), data.get("cwd") or os.getcwd(), gated)
    elif name.startswith("mcp__") and name.endswith("create_pull_request"):
        why = check_mcp(tool_input, gated)
    else:
        why = None
    if why:
        print(HELP.format(why=why), file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
