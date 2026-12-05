# ai-setup

My personal Claude Code setup, packaged the way [mattpocock/skills](https://github.com/mattpocock/skills) does it: one repo that is both a **plugin marketplace** and a **dotfiles-style installer**. Clone it on a new machine, run one script, and every skill, plugin, output style, and status line I use is back.

```bash
git clone git@github.com:said-zenhr/ai-setup.git ~/Desktop/ai-setup && ~/Desktop/ai-setup/install.sh
```

Or, inside a Claude Code session, just the plugins:

```
/plugin marketplace add said-zenhr/ai-setup
/plugin install said-skills@said
/plugin install scribe@said
/plugin install plain@said
/plugin install pr-guards@said
```

## What's inside

```
.claude-plugin/marketplace.json   # marketplace "said": lists the plugins below
plugins/
  said-skills/                    # my own skills + the "Terse" output style
  scribe/                         # Obsidian vault recorder + vault-export (sanitized zip to a personal vault)
  plain/                          # STE100 replies with a 30-900 word cap (hooks + command)
  pr-guards/                      # blocks PRs without a filled Tested block, on repos listed locally
  training-wheels/                # learning guardrails for junior devs (disabled by default)
config/
  settings.json                   # sanitized ~/.claude/settings.json (model, effort, plugins, status line)
  statusline.sh                   # dir · branch · model · effort · context % · cost · rate-limit reset
  statusline.swift                # Clawd status line; install.sh builds it to ~/.claude/statusline
  CLAUDE.md                       # global rules (generic; company rules go in ~/.claude/rules/local/)
  rules/                          # always-loaded rules (pstack model configuration)
  scripts/                        # helpers the daily-paper skill calls (Reddit mirror reader)
  mcp.example.json                # user-scope MCP servers
third-party/
  skills.txt                      # skills pulled from other people's repos via `npx skills`
  plugins.txt                     # plugins from other marketplaces (official, warp, ponytail, pstack, caveman)
scripts/
  sync-from-local.sh              # pull live ~/.claude changes back into this repo
  validate.sh                     # what CI runs
docs/INVENTORY.md                 # full snapshot of the setup, for reference
bin/orca-dash                     # terminal dashboard for Orca + Claude Code sessions (alias: tabs)
install.sh                        # the one-shot installer
```

### orca-dash

A full-screen terminal dashboard for every Orca tab, run with `tabs`. Python standard library only.

- Groups sessions under their Orca worktree (and the ⌥⌘A floating panel), with the worktrees each Claude session made shown under it.
- States: **Needs you** (permission prompt), **Ready** (Claude replied after you last looked at the tab), **Working**, **Idle**.
- `↵` or a double click opens the tab; `/` filters; `s` sorts (state, recent, oldest, name, hot→cool, cool→hot tab color); `r` renames the tab; `R` refreshes.
- `v` switches to a creature view: each tab is a Clawd with its own hat, legs and color. It sleeps when idle, types on a laptop when working, waves when Ready and hops when it becomes Ready; awake Clawds blink and look around. `n` names it.
- `w` whips, `f` feeds (random food) and `p` pats a Clawd, with sounds from `sounds/` (right-click whips, middle-click pats). Feeding wakes a sleeping Clawd for 4 seconds.
- Settings and Clawd names live in `~/.orca-dash.json`.

Data sources: `orca terminal list/read/switch/rename`, `orca worktree list`, `~/.claude/sessions/*.json` (pid → session id, mapped to a tab through the process's `ORCA_TERMINAL_HANDLE`), session transcripts (last reply time), and Orca's `profile-state.db`, read only (tab color, `lastFocusedAt`).

### Plugins in this marketplace

| Plugin | What it does | Default |
|---|---|---|
| `said-skills` | `/terse-executor`, `/rails-code-review`, `/describe-pr`, `/morning-brief`, `/code-mentor`, `/engineer-agent-builder`, `/daily-paper`, `/concise-output`, `/bro`, plus the **Terse** output style | on |
| `scribe` | `/scribe`, `/scribe-backfill`, `/scribe-due`. Records decisions, meetings, insights and todos into my Obsidian vault with word budgets, link enforcement and an end-of-session safety net. Ticket keys, repo labels and the owner line come from `~/.claude/rules/local/scribe.json` | on |
| `plain` | `/plain 1-7`, a level name (`whisper` to `essay`), a word count 30-900, or `off`. Claude replies in ASD-STE100 Simplified Technical English within a word cap from 30 to 900 words. A hook adds the rules to every prompt; a Stop hook counts words and sentences over 20 words and warns on the next turn | on |
| `pr-guards` | A PreToolUse hook on `gh pr create` and GitHub MCP `create_pull_request`. On repos listed in `~/.claude/rules/local/pr-tested-repos.txt` (`owner` or `owner/repo` per line) it blocks the PR unless the body has a `Tested` block with two or more bullets, one real check beyond specs, and no `<placeholders>`. No list = off. Self-check: `python3 plugins/pr-guards/scripts/test_pr_tested_gate.py` | on |
| `training-wheels` | `/training-wheels`, `/tw-level`, `/tw-stats`, `/tw-gaps`, plus the `tw-protocol` terminal dashboard. Socratic hints over answers, XP and kata progression, strict-mode file gate | off |

### Third-party skills

Not vendored. Installed with the [`skills`](https://github.com/vercel-labs/skills) CLI so they track upstream:

| Source | Skills |
|---|---|
| `mattpocock/skills` | grill-me, grilling, tdd, code-review, diagnose, to-spec, to-tickets, implement, wayfinder, research, prototype, teach, handoff, zoom-out, writing-* and ~30 more |
| `vercel-labs/agent-skills` | vercel-react-best-practices |
| `vercel-labs/skills` | find-skills |
| `stablyai/orca` | orca-cli, orchestration, computer-use |
| `devmartinese/awwwards-animations-skill` | awwwards-animations |
| `dylantarre/animation-principles` | exaggerated-clarity |
| `guia-matthieu/clawfu-skills` | yc-pitch-deck |
| `patricio0312rev/skills` | explaining-code |
| `ntcoding/claude-skillz` | concise-output |

Full list in [`third-party/skills.txt`](third-party/skills.txt). Update all with `npx skills update -g`.

### Third-party plugins

| Plugin | Marketplace | Default |
|---|---|---|
| ruby-lsp | claude-plugins-official | on |
| swift-lsp | claude-plugins-official | on |
| chrome-devtools-mcp | claude-plugins-official | on |
| theme-examples | claude-plugins-official | on |
| warp | warpdotdev/claude-code-warp | on |
| ponytail | DietrichGebert/ponytail | on |
| pstack | cursor/plugins | on |
| caveman | JuliusBrussee/caveman | off |

## How the installer works

`install.sh` is idempotent. It:

1. Adds this repo (or the local clone, if you ran it from one) and the third-party marketplaces.
2. Installs every plugin at user scope and disables the ones marked `disabled`.
3. Copies `statusline.sh` to `~/.claude/` and builds `statusline.swift` to `~/.claude/statusline` (a wrapper for `statusline.sh` when `swiftc` is missing).
4. Copies `config/CLAUDE.md` and `config/rules/*.md` into `~/.claude/` when absent (yours win), the daily-paper helpers into `~/.claude/scripts/`, and makes `~/.claude/rules/local/`.
5. Writes `settings.json` if none exists, otherwise **merges** it in with your existing values winning (a timestamped backup is kept).
6. Links `tw-protocol` into `~/.local/bin` (and adds that to PATH in `.zshrc`) so the training-wheels dashboard runs from any directory.
7. Installs third-party skills with `npx skills add … -g`. Skip with `SKIP_THIRD_PARTY=1`.

Training-wheels XP state is per machine: `~/.claude/training-wheels/state.json` and `state.sig`. Copy both to carry progress to a new Mac.

Not managed by this repo, on purpose:

- **Orca agent hooks** in `settings.json`. They are written by the Orca app and point at machine-local scripts.
- **Auto-mode environment profile**. It describes my employer's repos and infra. Regenerate it with `/auto-mode` in the trusted repo.
- **Project-scope MCP servers** (TablePlus, side-project). Those belong in each project's `.mcp.json`.
- **Memory** under `~/.claude/projects/*/memory`. Per-machine, per-project.
- **claude.ai connectors** (Slack, Jira, Gmail, Figma…). Those are attached to the account, not the machine.

## Local, untracked files

This repo is public. Anything tied to an employer (company and repo names, internal hosts, ticket keys, policies) lives only on the machine, in `~/.claude/rules/local/`:

| File | Read by | Holds |
|---|---|---|
| `*.md` | Claude Code, every session | company rules, forbidden connectors, house formats |
| `pr-tested-repos.txt` | `pr-guards` | repos whose PRs need a Tested block |
| `sync-ignore.txt` | `sync-from-local.sh` | own skills that must never be copied here |
| `leak-patterns.txt` | `validate.sh` | regexes that must never appear in the repo |
| `scribe.json` | `scribe` | `jira_keys`, `repo_labels`, `link_examples`, `owner_line` |

## Keeping the repo current

Edit skills in `~/.claude/skills/<name>/` as usual, then:

```bash
scripts/sync-from-local.sh   # copies own skills, output styles, statusline, settings, lists
scripts/validate.sh
git commit -am "sync" && git push
```

Skills in `~/.claude/skills` that are symlinks are third-party (`npx skills` installs them into `~/.agents/skills` and links them). Only real directories that are not in `~/.agents/.skill-lock.json` or `~/.claude/rules/local/sync-ignore.txt` get copied into `plugins/said-skills`. `validate.sh` then fails on any line that matches `leak-patterns.txt`.

## Conventions

- One plugin per concern. `said-skills` is the grab bag; anything with hooks or scripts gets its own plugin.
- A skill is a directory with a `SKILL.md` whose `name:` matches the directory. Supporting files go next to it (`references/`, `assets/`).
- Skills meant to be typed as `/commands` set `disable-model-invocation: true`. Skills meant to trigger automatically write a strong `description:` with the phrases that should trigger them.
- Plugin `version` bumps in `plugin.json` when behaviour changes. `claude plugin update said-skills@said` pulls it.
- `scripts/validate.sh` must pass before push. CI runs the same script.

## License

MIT for everything in `plugins/`. Third-party skills keep their own licenses upstream.
