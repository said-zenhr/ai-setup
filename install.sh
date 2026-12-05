#!/usr/bin/env bash
# One-shot install of Sai'd's Claude Code setup on a fresh machine. Idempotent; safe to re-run.
#   git clone git@github.com:said-zenhr/ai-setup.git ~/Desktop/ai-setup && ~/Desktop/ai-setup/install.sh
# Run it from a clone: the clone (over SSH) is the source for every file it copies.
set -euo pipefail

REPO="said-zenhr/ai-setup"
MARKETPLACE="said"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
SKIP_THIRD_PARTY="${SKIP_THIRD_PARTY:-0}"

log()  { printf '\033[1;32m▸\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!\033[0m %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1 ($2)"; exit 1; }; }

need claude "install Claude Code first: https://code.claude.com/docs/en/setup"
need jq     "brew install jq"
need git    "install git"

# Running from a clone? Use it as the marketplace source so local edits are what gets installed.
if [ -n "$HERE" ] && [ -f "$HERE/.claude-plugin/marketplace.json" ]; then
  SOURCE="$HERE"
else
  echo "run install.sh from a clone: git clone git@github.com:$REPO.git && ./ai-setup/install.sh"; exit 1
fi

log "Adding marketplaces"
add_mp() { claude plugin marketplace add "$1" >/dev/null 2>&1 && log "  added $1" || log "  already have $1"; }
add_mp "$SOURCE"
add_mp warpdotdev/claude-code-warp
add_mp DietrichGebert/ponytail
add_mp JuliusBrussee/caveman
add_mp cursor/plugins

log "Installing plugins"
inst() { # <plugin@marketplace> <enabled|disabled>
  claude plugin install "$1" --scope user >/dev/null 2>&1 && log "  installed $1" || log "  already have $1"
  if [ "$2" = "disabled" ]; then claude plugin disable "$1" --scope user >/dev/null 2>&1 || true; fi
}
inst "said-skills@$MARKETPLACE" enabled
inst "scribe@$MARKETPLACE" enabled
inst "plain@$MARKETPLACE" enabled
inst "pr-guards@$MARKETPLACE" enabled
inst "training-wheels@$MARKETPLACE" disabled
grep -v '^\s*#' "$HERE/third-party/plugins.txt" | grep -v '^\s*$' | while read -r p state; do inst "$p" "$state"; done

log "Status line"
mkdir -p "$CLAUDE_DIR"
cp "$HERE/config/statusline.sh" "$CLAUDE_DIR/statusline.sh"
chmod +x "$CLAUDE_DIR/statusline.sh"
# settings.json points at ~/.claude/statusline: the Swift build (Clawd) when swiftc exists, else a wrapper for statusline.sh.
cp "$HERE/config/statusline.swift" "$CLAUDE_DIR/statusline.swift"
if command -v swiftc >/dev/null 2>&1 && swiftc -O "$CLAUDE_DIR/statusline.swift" -o "$CLAUDE_DIR/statusline" 2>/dev/null; then
  log "  built ~/.claude/statusline (Swift)"
else
  printf '#!/usr/bin/env bash\nexec bash "$HOME/.claude/statusline.sh"\n' > "$CLAUDE_DIR/statusline"
  chmod +x "$CLAUDE_DIR/statusline"
  log "  no swiftc; ~/.claude/statusline runs statusline.sh"
fi

log "Global CLAUDE.md, rules and scripts"
mkdir -p "$CLAUDE_DIR/rules/local" "$CLAUDE_DIR/scripts"
if [ ! -f "$CLAUDE_DIR/CLAUDE.md" ]; then
  cp "$HERE/config/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"; log "  wrote ~/.claude/CLAUDE.md"
elif ! cmp -s "$HERE/config/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"; then
  warn "  ~/.claude/CLAUDE.md differs from config/CLAUDE.md; kept yours (diff them by hand)"
fi
for f in "$HERE"/config/rules/*.md; do
  [ -f "$CLAUDE_DIR/rules/$(basename "$f")" ] || { cp "$f" "$CLAUDE_DIR/rules/"; log "  rules/$(basename "$f")"; }
done
cp "$HERE"/config/scripts/*.py "$CLAUDE_DIR/scripts/"   # helpers the daily-paper skill calls
log "  company-specific rules go in ~/.claude/rules/local/ (not in this repo)"

log "Settings"
TEMPLATE="$HERE/config/settings.json"
TARGET="$CLAUDE_DIR/settings.json"
if [ ! -f "$TARGET" ]; then
  cp "$TEMPLATE" "$TARGET"; log "  wrote $TARGET"
else
  # Merge: template keys fill in only where the existing file has no value. Existing wins on conflict.
  cp "$TARGET" "$TARGET.bak.$(date +%Y%m%d%H%M%S)"
  jq -s '.[0] * .[1]' "$TEMPLATE" "$TARGET" > "$TARGET.tmp" && mv "$TARGET.tmp" "$TARGET"
  log "  merged into existing $TARGET (backup kept; your values win)"
fi

log "tw-protocol command"
TW_SRC="${HERE:+$HERE/plugins/training-wheels/bin/tw-protocol}"
if [ -n "$TW_SRC" ] && [ -f "$TW_SRC" ]; then
  mkdir -p "$HOME/.local/bin"
  ln -sf "$TW_SRC" "$HOME/.local/bin/tw-protocol"
  RC="$HOME/.zshrc"; [ -n "${ZDOTDIR:-}" ] && RC="$ZDOTDIR/.zshrc"
  if ! grep -qs '\.local/bin' "$RC"; then
    printf '\n# ai-setup: user binaries (tw-protocol)\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$RC"
    log "  added ~/.local/bin to PATH in $RC (open a new terminal)"
  fi
  log "  ~/.local/bin/tw-protocol → $TW_SRC"
else
  warn "not running from a clone; skipping tw-protocol. Clone the repo and re-run ./install.sh"
fi

log "orca-dash command (alias: tabs)"
DASH_SRC="${HERE:+$HERE/bin/orca-dash}"
if [ -n "$DASH_SRC" ] && [ -f "$DASH_SRC" ]; then
  mkdir -p "$HOME/.local/bin"
  ln -sf "$DASH_SRC" "$HOME/.local/bin/orca-dash"
  RC="$HOME/.zshrc"; [ -n "${ZDOTDIR:-}" ] && RC="$ZDOTDIR/.zshrc"
  grep -qs '^alias tabs=' "$RC" || printf '\n# ai-setup: Orca session dashboard\nalias tabs=orca-dash\n' >> "$RC"
  log "  ~/.local/bin/orca-dash → $DASH_SRC"
else
  warn "not running from a clone; skipping orca-dash. Clone the repo and re-run ./install.sh"
fi

if [ "$SKIP_THIRD_PARTY" != "1" ]; then
  log "Third-party skills (via npx skills)"
  if command -v npx >/dev/null 2>&1; then
    LIST="$HERE/third-party/skills.txt"
    grep -v '^\s*#' "$LIST" | grep -v '^\s*$' | while read -r repo skills; do
      log "  $repo → $skills"
      npx -y skills@latest add "$repo" --skill "${skills//,/ }" -g -y -a claude-code >/dev/null 2>&1 || warn "  failed: $repo (re-run: npx skills add $repo -g)"
    done
  else
    warn "npx not found; skipping third-party skills. Install Node 22.20+ and re-run, or SKIP_THIRD_PARTY=1."
  fi
fi

log "Checking Orca hooks"
if [ -d "$HOME/.orca/agent-hooks" ]; then
  log "  found ~/.orca/agent-hooks (Orca owns the 12 hook entries in settings.json)"
else
  warn "  ~/.orca/agent-hooks missing — the hooks block in settings.json will not fire."
  warn "  Install Orca to restore it; this repo deliberately does not vendor generated hooks."
fi

log "Done. Start a new Claude Code session, then run /plugin to confirm, and /output-style Terse."
log "Training-wheels XP lives in ~/.claude/training-wheels/{state.json,state.sig}. Copy both files from the old Mac to keep progress."
