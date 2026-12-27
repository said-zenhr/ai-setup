#!/usr/bin/env bash
# Local + CI validation. Uses `claude plugin validate` when available, always checks JSON and skill frontmatter.
set -euo pipefail
cd "$(dirname "$0")/.."
fail=0
for f in $(git ls-files '*.json' 2>/dev/null || find . -name '*.json' -not -path './.git/*'); do
  jq empty "$f" || { echo "bad JSON: $f"; fail=1; }
done
for s in plugins/*/skills/*/SKILL.md; do
  head -20 "$s" | grep -q '^name:' || { echo "missing name: $s"; fail=1; }
  head -20 "$s" | grep -q '^description:' || { echo "missing description: $s"; fail=1; }
  dir="$(basename "$(dirname "$s")")"
  n="$(head -20 "$s" | sed -n 's/^name: *//p' | head -1 | tr -d '"')"
  [ "$n" = "$dir" ] || { echo "name '$n' != dir '$dir': $s"; fail=1; }
done
for p in plugins/*/; do
  [ -f "$p/.claude-plugin/plugin.json" ] || { echo "no plugin.json: $p"; fail=1; }
  jq -r .name "$p/.claude-plugin/plugin.json" | grep -qx "$(basename "$p")" || { echo "plugin name != dir: $p"; fail=1; }
done
jq -r '.plugins[].source' .claude-plugin/marketplace.json | while read -r src; do
  case "$src" in ./*) ;; *) echo "marketplace source must be a repo-relative path (./plugins/x): $src"; fail=1 ;; esac
  [ -d "$src" ] || { echo "marketplace points at missing plugin: $src"; fail=1; }
done
bash -n install.sh scripts/*.sh config/statusline.sh
python3 plugins/pr-guards/scripts/test_pr_tested_gate.py >/dev/null || { echo "pr-guards self-check failed"; fail=1; }
python3 plugins/loop-guard/scripts/test_loop_guard.py >/dev/null || { echo "loop-guard self-check failed"; fail=1; }
python3 plugins/scribe/scripts/test_scribe.py >/dev/null || { echo "scribe recorder self-check failed"; fail=1; }
python3 plugins/scribe/scripts/vault_export.py selftest >/dev/null || { echo "vault-export self-check failed"; fail=1; }
# Leak scan: patterns live in a local, untracked file (company names, hosts, ticket keys). Skipped in CI.
LEAKS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/rules/local/leak-patterns.txt"
if [ -f "$LEAKS" ]; then
  if git ls-files -z | xargs -0 grep -nIiE -f <(grep -v '^\s*#' "$LEAKS" | grep -v '^\s*$') -- 2>/dev/null; then
    echo "leak scan: the lines above match $LEAKS"; fail=1
  fi
fi
if command -v claude >/dev/null 2>&1; then
  claude plugin validate . && for p in plugins/*/; do claude plugin validate "$p"; done
fi
[ "$fail" = 0 ] && echo "OK" || exit 1
