# Vault export: import

Profile: **{profile}**.

This folder is a one-way export of notes from a work vault. `Work/` holds every exported note.
`manifest.json` names the export id, the profile and the files.

- `personal`: general learnings, templates and hubs. Company, people and system names are
  replaced by aliases. It may go into a personal vault.
- `internal`: real names and work notes. It belongs on a company device only. If the profile
  above is `internal` and this is a personal device, stop: do not import, and say why.

For a Claude agent that imports it:

1. Ask for the vault path if you do not know it.
2. Run `sh import.sh "<vault path>" {profile}` from this folder. The profile argument must match
   the export; never pass another profile to make it pass.
3. Report the line it prints: imported, already imported (no change), or refused (wrong profile,
   older export, a `Work/` that holds the other profile or that no import made).

Rules:
- Never edit files in `<vault>/Work/` by hand. The next import replaces the whole folder.
- Never copy files from `Work/` into other folders of the vault, and never move notes into `Work/`.
- `import.sh` touches only `<vault>/Work/`. If it fails, report the error; do not work around it.
