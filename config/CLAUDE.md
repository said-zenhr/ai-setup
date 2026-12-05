# Global rules

## Answers
- Put the plain answer first, in one or two sentences. Details come after, and only if they help.
- Do what was asked. When asked to run something (a command, a skill, /insights), run it; do not guess its output.
- Keep every item of a list the user gave. Never drop, merge or reorder items without saying so.
- No refactors, renames or cleanups outside the scope of the task. Note them instead.
- Never suggest or use a connector, tool or service that a local rule forbids (see `~/.claude/rules/local/`).

## Code tasks
- Code tasks run as a pipeline: an implementer writes the code and opens the PR, a fresh-context reviewer reviews only the diff, the implementer fixes the findings (cap 3 rounds), then the user reviews last.
- Before the implementer starts, a planning agent reads the ticket and the code and lists open decisions. The user answers them; then the implementer starts and logs each judgment call it made where the spec was silent, least confident first.
- Verify before the PR: a PR needs a Tested block with a real check, not only specs (the `pr-guards` plugin enforces this on repos listed locally).

## Git
- Commits are signed over SSH. Never commit unsigned, and never work around a signing failure: stop and report it.
- No `Co-Authored-By` or other AI trailers in commits or PR bodies.
- Use SSH remotes (`git@github.com:owner/repo.git`). Never switch a remote to HTTPS or add a credential helper.

## Local rules
Company names, internal hosts, repo lists and policies stay out of this public file. Put them in `~/.claude/rules/local/*.md` (never committed); Claude Code loads `~/.claude/rules/` on every session.
