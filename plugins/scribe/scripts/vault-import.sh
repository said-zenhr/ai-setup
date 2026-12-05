#!/bin/sh
# Import a vault export. Run from the unzipped export folder:
#   sh import.sh /path/to/vault
# The vault decides what it accepts, never the zip or the agent: a vault takes an internal export
# only when a human has written the word internal into <vault>/.vault-export-profile.
# No marker means personal. Any other marker content is refused.
# Replaces <vault>/Work/ with this export's Work/. Touches nothing else in the vault.
# Same export id as the one already imported: no change. Older export or other profile: refused.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
[ $# -eq 1 ] || { echo "usage: sh import.sh /path/to/vault" >&2; exit 2; }
vault=$1
[ -d "$vault" ] || { echo "not a folder: $vault" >&2; exit 2; }
accepts=personal
if [ -e "$vault/.vault-export-profile" ]; then
  accepts=$(tr -d ' \t\r\n' < "$vault/.vault-export-profile")
  case $accepts in personal | internal) ;; *)
    echo "refused: $vault/.vault-export-profile must hold personal or internal" >&2; exit 1 ;;
  esac
fi
[ -f "$here/manifest.json" ] && [ -d "$here/Work" ] || { echo "run this from the unzipped export folder" >&2; exit 2; }

id_of() { sed -n 's/^ *"id": *\([0-9]*\),*$/\1/p' "$1" | head -1; }
profile_of() { sed -n 's/^ *"profile": *"\([a-z]*\)".*/\1/p' "$1" | head -1; }
numeric() { case $1 in '' | *[!0-9]*) return 1 ;; esac; }
new=$(id_of "$here/manifest.json")
profile=$(profile_of "$here/manifest.json")
numeric "$new" || { echo "refused: manifest id is not a number" >&2; exit 1; }
[ "$profile" = "$accepts" ] || {
  echo "refused: this is a $profile export and $vault accepts $accepts exports only" >&2; exit 1; }
old=0
if [ -f "$vault/Work/.export-manifest.json" ]; then
  old=$(id_of "$vault/Work/.export-manifest.json")
  had=$(profile_of "$vault/Work/.export-manifest.json")
  numeric "$old" || { echo "refused: $vault/Work/.export-manifest.json has no numeric id" >&2; exit 1; }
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
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp"
cp -R "$here/Work/." "$tmp/"
cp "$here/manifest.json" "$tmp/.export-manifest.json"
[ -d "$vault/Work" ] && mv "$vault/Work" "$trash"
if ! mv "$tmp" "$vault/Work"; then
  [ -d "$trash" ] && mv "$trash" "$vault/Work"  # put the old Work/ back
  echo "failed: could not move the new Work/ into place; the old one is unchanged" >&2; exit 1
fi
rm -rf "$trash"
echo "imported $profile export $new: $(find "$vault/Work" -type f ! -name .export-manifest.json | wc -l | tr -d ' ') files in $vault/Work (was ${old})"
