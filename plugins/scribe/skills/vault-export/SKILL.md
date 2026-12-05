---
name: vault-export
description: One-way export of the work Obsidian vault as a zip, per profile. The personal profile (default) marks exportable notes, rewrites them with fixed aliases for every company, system, ticket and person name, and blocks on a deterministic leak check. The internal profile keeps real names for use inside the company. Use when the user says "vault export", "export my vault", "export notes to personal", "internal export", or /vault-export.
---

# Vault export

Work vault → another vault, one way, as `~/Downloads/vault-export-<profile>-<id>.zip`.
No human gate: you decide marks and aliases; the deterministic checks are the only gate.

Engine (call it in full; a shell variable holding the command breaks in zsh):
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/vault_export.py" [--profile personal|internal] <command>`.
Below, `vault_export.py X` means that call. Selection rules per profile live in
`scripts/vault_export.json`.

| Profile | Selects | Rewrite | Checks |
|---|---|---|---|
| `personal` (default) | `export: personal`, minus never-leave folders and types | aliases + generalize | leak + secrets, always |
| `internal` | `export: personal` or `export: internal` | none, real names stay | secrets only |

Never add a way around the personal leak check. Never mark a note that holds a secret or credential.

Private files (never in a repo, never in the zip) live in `~/.claude/rules/local/vault-export/`
(a fixed path): `aliases.tsv` (real<TAB>alias; alias `=` marks a public name), `leak-patterns.txt`
(extra case-insensitive regexes: repo names, internal domains, colleague first names),
`public-hosts.txt` (hosts a URL may point to), and per profile `state.json` and `out/`.

The personal leak check fails closed. It blocks when `aliases.tsv` or `leak-patterns.txt` is
empty, and on any hit of: a real name from the table, the title of any vault note that is not
exported (people, sessions and projects included), a ticket key, an email, an internal host or
private IP, or a URL whose host is not public (built-in list plus `public-hosts.txt`).

## Personal run

1. `vault_export.py status`. It lists marked notes (new / changed / unchanged / removed),
   unreviewed notes, and wikilink targets with no alias.
2. **Review each unreviewed note.** Read it. Mark it only if it holds a general learning that
   survives without company context: an evergreen, a how-to, a tool or writing guide, a
   template, a category hub or base, Claude's own margins. Never: people, meetings, sessions,
   dailies, projects, incidents, system designs, customer data, anything whose point is the
   company. (The script blocks the obvious folders and types; you judge the rest.)
   - Mark: add `export: personal` to the frontmatter (a `.base` file: first line
     `# export: personal`; a note with no frontmatter: add `---`/`export: personal`/`---`).
     Use `perl`/`sed`, not Edit, so the scribe gate does not re-check budgets. Touch nothing else.
   - Otherwise: `vault_export.py skip "<path>" "<reason, 3-6 words>"`. It is not reviewed again
     until it changes.
   - Commit the marks in the vault repo, only files whose sole change is the mark:
     `git -C <vault> commit -m "Mark notes for personal export" -- <files>`. Leave files with
     other uncommitted edits or untracked files alone, and count them in the report.
3. **Aliases.** For each name in the new or changed marked notes that is a company, customer,
   colleague, system, repo, service, team or channel, run `vault_export.py alias "<real>" "<alias>"`.
   It prints the alias in use; an existing name keeps its alias forever. Style: people
   `Colleague A`, `Colleague B` …; the employer `the company`; products and repos by role
   (`the monolith`, `the billing system`). Pick alias words that are not also note titles: the
   title scan blocks them, and draft refuses a link whose title sits inside an alias. For a public name (a book author, a tool, a
   category hub, a generic word that is also a note title) run `vault_export.py alias "<name>" "="`:
   it stays as is and the title scan skips it. Never mark a company, colleague or system as
   public. Any link target still without an alias at draft time gets `Colleague X` (person
   notes) or `Topic X` automatically. Add colleague first names to `leak-patterns.txt`, and public
   hosts of URLs you keep to `public-hosts.txt` (a host, or `github.com/<org>` for a public org; the
check covers URLs with and without a scheme).
4. **Rewrite** each new or changed note:
   - `vault_export.py draft "<path>"` writes a first pass to `personal/out/`: aliases applied,
     frontmatter cut to `type`, `description`, `tags` (templates, hubs and bases keep theirs),
     links to exported notes kept, other links turned to plain text, other embeds dropped.
   - Then edit that output file. Replace `Topic X` with plain words where the sentence needs it.
     Drop ticket keys, PR numbers, internal URLs and paths, emails,
     customer numbers, internal identifiers (env vars, flag names). Fix grammar the aliases broke
     ("the the"). Keep the lesson. If nothing general remains, remove the mark and `skip` it.
5. `vault_export.py pack`. It fails on any output older than its source, any leak or secret hit.
   Fix the output (or add the alias or pattern) and run it again. Never weaken a pattern to pass.
6. Report the pack output: zip path, profile, exported, skipped with reasons, new aliases count,
   check result, plus marks left uncommitted. Never print real names from `aliases.tsv`.

## Internal run

1. `vault_export.py --profile internal status`. Mark notes with `export: internal` when asked;
   work notes are allowed, secrets and credentials never.
2. `vault_export.py --profile internal pack`. It copies marked notes as they are (minus the
   mark), runs the secrets check and writes the zip.

## Import side

The zip holds `Work/`, `manifest.json` (id, profile, source hash per note), `import.sh` and
`IMPORT.md`. Unzip it, then `sh import.sh "<vault>"`. The vault decides what it accepts: a vault
takes internal exports only when its owner has written `internal` into
`<vault>/.vault-export-profile`; no file means personal. Never create that file for anyone.
Same id: no change. Profile the vault does not accept, non-numeric or older id, or a `Work/` no
import made: refused. Otherwise `Work/` is replaced
in one swap; nothing outside it is touched. Never edit `Work/` by hand.
