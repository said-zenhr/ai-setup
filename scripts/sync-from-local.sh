#!/usr/bin/env bash
# Pull the live ~/.claude state back into this repo so the repo stays the source of truth.
# Copies: own skills, output styles, statusline, rules, daily-paper helpers, sanitized settings, lists.
# Never copies: third-party skills (symlinks or listed in ~/.agents/.skill-lock.json), skills named in
# ~/.claude/rules/local/sync-ignore.txt (company-specific ones), rules/local/, ~/.claude/hooks,
# ~/.claude/CLAUDE.md. Plugin hooks in plugins/ are edited in the repo and never overwritten here.
set -euo pipefail
cd "$(dirname "$0")/.."
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
LOCK="$HOME/.agents/.skill-lock.json"
IGNORE="$CLAUDE_DIR/rules/local/sync-ignore.txt"   # one skill name per line; # comments

third_party() { [ -f "$LOCK" ] && jq -e --arg n "$1" '.skills | has($n)' "$LOCK" >/dev/null; }
ignored() { [ -f "$IGNORE" ] && sed 's/#.*//' "$IGNORE" | tr -d ' \t' | grep -qx "$1"; }

echo "▸ own skills"
for d in "$CLAUDE_DIR"/skills/*/; do
  name="$(basename "$d")"
  [ -L "${d%/}" ] && continue                          # symlinks = third-party (npx skills)
  third_party "$name" && continue                      # copied by npx skills; tracked in third-party/skills.txt
  ignored "$name" && { echo "  skip $name (sync-ignore)"; continue; }
  [ -f "$d/SKILL.md" ] || continue                     # not a skill (e.g. app sync folders)
  rm -rf "plugins/said-skills/skills/$name"
  cp -R "$d" "plugins/said-skills/skills/$name"
  echo "  $name"
done
find plugins -name .DS_Store -delete

echo "▸ output styles, statusline, rules, scripts"
cp "$CLAUDE_DIR"/output-styles/*.md plugins/said-skills/output-styles/ 2>/dev/null || true
cp "$CLAUDE_DIR/statusline.sh" config/statusline.sh
[ -f "$CLAUDE_DIR/statusline.swift" ] && cp "$CLAUDE_DIR/statusline.swift" config/statusline.swift
cp "$CLAUDE_DIR"/rules/*.md config/rules/ 2>/dev/null || true   # top level only; rules/local/ stays local
for f in config/scripts/*.py; do cp "$CLAUDE_DIR/scripts/$(basename "$f")" "$f" 2>/dev/null || true; done

echo "▸ settings (sanitized: hooks, autoMode, machine paths dropped; repo-only keys kept)"
jq -s '.[0] * (.[1] | del(.hooks, .autoMode, .skipDangerousModePermissionPrompt))
       | .statusLine = {type:"command", command:"~/.claude/statusline", refreshInterval:1}' \
    config/settings.json "$CLAUDE_DIR/settings.json" > config/settings.json.tmp
mv config/settings.json.tmp config/settings.json

echo "▸ third-party skills list"
if [ -f "$LOCK" ]; then
  {
    echo "# Third-party skills installed with \`npx skills add <repo> --skill <names> -g -y\`."
    echo "# One line per source repo: <owner/repo> <comma-separated skill names>"
    echo "# Not vendored here on purpose: they update from upstream via \`npx skills update -g\`."
    echo
    # lock entries first; then keep sources the lock does not know (installed before it, or by hand)
    { jq -r '.skills | to_entries | group_by(.value.source)[] | "\(.[0].value.source) \([.[].key] | sort | join(","))"' "$LOCK"
      grep -v '^\s*#' third-party/skills.txt | grep -v '^\s*$'
    } | awk '!seen[$1]++' | sort
  } > third-party/skills.txt.tmp
  mv third-party/skills.txt.tmp third-party/skills.txt
fi

echo "▸ plugins"
{
  echo "# Third-party plugins: <plugin>@<marketplace>  <enabled|disabled>"
  echo "# Marketplaces are declared in config/settings.json (extraKnownMarketplaces); install.sh adds them."
  jq -r '.enabledPlugins | to_entries[] | select(.key | endswith("@said") | not) | "\(.key) \(if .value then "enabled" else "disabled" end)"' config/settings.json
} > third-party/plugins.txt

git status --short
echo "▸ run scripts/validate.sh before commit: it scans for leaks listed in ~/.claude/rules/local/leak-patterns.txt"
