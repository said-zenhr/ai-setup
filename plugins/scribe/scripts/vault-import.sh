#!/bin/sh
# Import a vault export into a personal vault. Run from the unzipped export folder:
#   sh import.sh /path/to/personal/vault
# Replaces <vault>/Work/ with this export's Work/. Touches nothing else in the vault.
# Same export id as the one already imported: no change. Older export or other profile: refused.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
vault=${1:?usage: sh import.sh /path/to/personal/vault}
[ -d "$vault" ] || { echo "not a folder: $vault" >&2; exit 2; }
[ -f "$here/manifest.json" ] && [ -d "$here/Work" ] || { echo "run this from the unzipped export folder" >&2; exit 2; }

id_of() { sed -n 's/^ *"id": *\([0-9]*\).*/\1/p' "$1" | head -1; }
profile_of() { sed -n 's/^ *"profile": *"\([a-z]*\)".*/\1/p' "$1" | head -1; }
new=$(id_of "$here/manifest.json")
profile=$(profile_of "$here/manifest.json")
old=0
if [ -f "$vault/Work/.export-manifest.json" ]; then
  old=$(id_of "$vault/Work/.export-manifest.json")
  had=$(profile_of "$vault/Work/.export-manifest.json")
  if [ "$had" != "$profile" ]; then
    echo "refused: $vault/Work holds the $had profile; this is a $profile export. Use another vault." >&2; exit 1
  fi
elif [ -e "$vault/Work" ]; then
  echo "refused: $vault/Work exists but no import made it; move it away first" >&2; exit 1
fi
if [ "$new" = "$old" ]; then echo "already imported: $profile export $new, no change"; exit 0; fi
if [ "$new" -lt "$old" ]; then echo "refused: export $new is older than the imported export $old" >&2; exit 1; fi

tmp="$vault/.Work.new.$$"
trash="$vault/.Work.old.$$"
trap 'rm -rf "$tmp" "$trash"' EXIT
mkdir "$tmp"
cp -R "$here/Work/." "$tmp/"
cp "$here/manifest.json" "$tmp/.export-manifest.json"
[ -d "$vault/Work" ] && mv "$vault/Work" "$trash"
mv "$tmp" "$vault/Work"
echo "imported $profile export $new: $(find "$vault/Work" -type f ! -name .export-manifest.json | wc -l | tr -d ' ') files in $vault/Work (was ${old})"
