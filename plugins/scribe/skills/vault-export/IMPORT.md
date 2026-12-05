# Vault export: import

Profile: **{profile}**.

This folder is a one-way export of notes from a work vault. The `personal` profile holds
general learnings, templates and hubs, with company, people and system names replaced by
aliases. The `internal` profile keeps real names and is for company devices only.
`Work/` holds every exported note. `manifest.json` names the export id, the profile and the files.

To import, for a Claude agent on the personal laptop:

1. Ask for the personal vault path if you do not know it.
2. Run `sh import.sh "<vault path>"` from this folder.
3. Report the line it prints: imported, already imported (no change), or refused (older export,
   or a vault whose `Work/` holds the other profile).

Rules:
- Never edit files in `<vault>/Work/` by hand. The next import replaces the whole folder.
- Never copy files from `Work/` into other folders of the vault, and never move personal notes into `Work/`.
- `import.sh` touches only `<vault>/Work/`. If it fails, report the error; do not work around it.
