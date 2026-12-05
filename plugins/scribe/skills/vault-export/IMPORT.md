# Vault export: import

Profile: **{profile}**.

This folder is a one-way export of notes from a work vault. `Work/` holds every exported note.
`manifest.json` names the export id, the profile and the files.

- `personal`: general learnings, templates and hubs. Company, people and system names are
  replaced by aliases. It may go into a personal vault.
- `internal`: real names and work notes. It belongs on a company device only.

The target vault decides what it accepts: `import.sh` takes an internal export only into a vault
whose owner has put the word `internal` in `<vault>/.vault-export-profile`. Without that file the
vault accepts personal exports only. Never create, edit or delete that file; only its owner does.

For a Claude agent that imports it:

1. Ask for the vault path if you do not know it.
2. Run `sh import.sh "<vault path>"` from this folder.
3. Report the line it prints: imported, already imported (no change), or refused (the vault does
   not accept this profile, older export, a `Work/` that no import made). On a refusal, stop.

Rules:
- Never edit files in `<vault>/Work/` by hand. The next import replaces the whole folder.
- Never copy files from `Work/` into other folders of the vault, and never move notes into `Work/`.
- `import.sh` touches only `<vault>/Work/`. If it fails, report the error; do not work around it.
