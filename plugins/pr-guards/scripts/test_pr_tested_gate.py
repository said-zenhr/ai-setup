#!/usr/bin/env python3
"""Self-check for pr_tested_gate.py. Run: python3 test_pr_tested_gate.py"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pr_tested_gate.py")

GOOD = """## Description
Fix X.

## Tested
- Env: local · sha abc123 · flags none
- Specs: spec/x_spec.rb, 4 examples, 0 failures (fails without the fix: yes)
- Real check: browser on demo data, result list shows 3 rows

## Done means
1. List shows rows - met: 3 rows in browser
2. Old link works - not met: needs staging
"""
NO_DONE = GOOD.split("## Done means")[0]
UNMARKED = GOOD.replace("- not met: needs staging", "- pending")
SPECS_ONLY = "## Tested\n- Specs: spec/x_spec.rb, 4 examples, 0 failures\n- CI green\n"
PLACEHOLDERS = "Tested:\n- Env: <local | dev> · sha 1\n- Real check: <...>\n"
ONE_BULLET = "## Tested\n- Real check: browser, ok\n\n## Notes\n- a\n- b\n"

REPOS = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
REPOS.write("# gated repos\nAcme\nsolo/app  # one repo of this owner\n")
REPOS.close()


def run(payload, repos=REPOS.name):
    env = dict(os.environ, PR_TESTED_REPOS_FILE=repos)
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    return p.returncode, p.stderr


def bash(cmd, cwd, repos=REPOS.name):
    return run({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd}, repos)


def repo(origin):
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", d], check=True)
    subprocess.run(["git", "-C", d, "remote", "add", "origin", origin], check=True)
    return d


def mcp(owner, body, repo_name="app"):
    return run({"tool_name": "mcp__github__create_pull_request",
                "tool_input": {"owner": owner, "repo": repo_name, "body": body}})


def main():
    work = repo("git@github.com:acme/web.git")
    mine = repo("https://github.com/someone/dotfiles.git")
    solo = repo("git@github.com:solo/app.git")
    solo_other = repo("git@github.com:solo/other.git")
    body = os.path.join(work, "body.md")
    cases = []

    def write(text):
        with open(body, "w") as f:
            f.write(text)

    write(GOOD)
    cases.append(("good body file", bash("gh pr create --title t --body-file body.md", work), 0))
    cases.append(("good -F after cd", bash(f"cd {work} && gh pr create -t t -F body.md", "/"), 0))
    write(SPECS_ONLY)
    cases.append(("specs only", bash("gh pr create -t t -F body.md", work), 2))
    write(PLACEHOLDERS)
    cases.append(("placeholders", bash("gh pr create -t t --body-file=body.md", work), 2))
    write(ONE_BULLET)
    cases.append(("one bullet then heading", bash("gh pr create -t t -F body.md", work), 2))
    cases.append(("no body, --fill", bash("gh pr create --fill", work), 2))
    cases.append(("inline body without Tested", bash('gh pr create -t t -b "fix"', work), 2))
    cases.append(("heredoc body with Tested",
                  bash("gh pr create -t t -F - <<'EOF'\n" + GOOD + "EOF", work), 0))
    cases.append(("missing body file", bash("gh pr create -t t -F nope.md", work), 2))
    cases.append(("--web is human", bash("gh pr create --web", work), 0))
    cases.append(("unlisted repo skipped", bash("gh pr create --fill", mine), 0))
    cases.append(("listed owner/repo enforced", bash("gh pr create --fill", solo), 2))
    cases.append(("other repo of that owner skipped", bash("gh pr create --fill", solo_other), 0))
    cases.append(("-R unlisted skipped", bash("gh pr create -R someone/x --fill", work), 0))
    cases.append(("-R listed owner enforced", bash("gh pr create -R ACME/web --fill", mine), 2))
    cases.append(("--repo=URL listed enforced",
                  bash("gh pr create --repo=https://github.com/solo/app --fill", mine), 2))
    cases.append(("no repo list: gate off", bash("gh pr create --fill", work, "/nonexistent"), 0))
    cases.append(("words inside a quoted prompt",
                  bash('claude -p "run: gh pr create --title t --body fix"', work), 0))
    cases.append(("other gh command", bash("gh pr view 1", work), 0))
    write(NO_DONE)
    cases.append(("no Done means", bash("gh pr create -t t -F body.md", work), 2))
    write(UNMARKED)
    cases.append(("Done means line unmarked", bash("gh pr create -t t -F body.md", work), 2))
    cases.append(("mcp good", mcp("Acme", GOOD), 0))
    cases.append(("mcp bad", mcp("Acme", "x"), 2))
    cases.append(("mcp listed owner/repo", mcp("solo", "x", "app"), 2))
    cases.append(("mcp unlisted", mcp("someone", "x"), 0))

    failed = 0
    for name, (code, err), want in cases:
        ok = code == want and (want == 0 or "Blocked" in err)
        failed += not ok
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f" (got {code}: {err[-200:]})"))
    print(f"{len(cases) - failed}/{len(cases)} passed")
    os.unlink(REPOS.name)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
