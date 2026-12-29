---
name: scribe
description: Record decisions, meetings, insights, and todos into the user's Obsidian vault (kepano-style + OKF). Use whenever the user dictates something to document ("I had a meeting...", "note this", "remind me", "todo"), asks what's due, or asks to record the session.
---

# Scribe

Vault: `~/Desktop/workspace/vault`. Engine: `${CLAUDE_PLUGIN_ROOT}/scripts/scribe.rb`.

## Style — non-negotiable

30 words that say it beat 200 that pad it. Declarative titles. No preamble,
no "In this meeting we discussed". Bullet fragments fine. The gate hook
DENIES over-budget notes (session 80w, then 40w for each update, meeting 100w,
evergreen 150w) and any note with <2 wikilinks — don't fight it, distill.

## Before writing ANY note

1. Search the vault (Grep/Glob) for an existing note on the topic — append or
   update, never create a duplicate.
2. Find link targets: matching files in `References/`, `Notes/`, people names.
   Link first mentions: `[[Alex]]`, `[[Acme]]`, `[[training-wheels]]`.
   Unresolved links fine — breadcrumbs.
3. Start from the matching template in `Templates/` when one exists.
4. Link every external reference, every mention: tickets
   `[ABC-1](https://example.atlassian.net/browse/ABC-1)`, PRs
   `[#12](https://github.com/acme/app/pull/12)` / `[web!3](https://bitbucket.org/acme/web/pull-requests/3)`,
   Confluence `[Page title](url)`. Look the URL up (gh, Jira, CQL) rather than guess the repo.
   The gate hook DENIES bare refs like `ABC-1`, `PR 12`, `#12`, `app#12`.
5. Set OKF frontmatter: `type`, one-line `description`, and `project:` linking the
   project note(s). At session end update that project's `## Anchor` (see vault AGENTS.md).

## Note shapes (kepano + OKF in one frontmatter)

Meeting → `Notes/YYYY-MM-DD Meeting with X.md`, template `Meeting Template.md`,
plus OKF fields:

```yaml
type: meeting-note
generated: { by: claude-fable-5, at: <iso> }
verified: false
```

Session log → `Sessions/YYYY-MM-DD HHmm <topic>.md`: what was asked, decided,
rejected and why, built, next steps. ≤80 words. Write what the user refused in one
line, `- Rejected: option — why not; option — why not`. This line is not counted.

To update a session note, never rewrite or shorten its old lines:
- Add the new results below them, under a heading `## YYYY-MM-DD HH:MM`: at most 3
  bullets and 40 words.
- Replace the `description` so that it covers the full note and not only the newest
  part, the one `- Next:` line at the end, and `generated`. Keep the file name, because
  links use it. In a second note, the description begins with the main subject of the chat.
- An old line is now false: keep it as `- ~~old line~~ (replaced YYYY-MM-DD HH:MM)` and
  write what is true now in a new bullet.
- The full note would go over 400 words: start a second note with the first line
  `Continues [[first note]].`, and end the first one with `Continued in [[second note]].`

Update `Sessions/index.md` (one line per note)
and append one line to `Sessions/log.md`.

Evergreen insight → `Notes/<declarative sentence>.md`, tag `0🌲`,
categories `[[Evergreen]]`, ≥2 links, ≤150 words.

## Decisions and refused options

A decision goes in the table of the project's `## Anchor`:
`| decision [[YYYY-MM-DD note]] | why | rejected |`

Example: `| Cache in Redis [[2026-01-02 Cache choice]] | shared by all servers | Memcached — no persistence (reopen if we drop persistence) |`

- Rejected: `option — why not`, separated by `;`. Use the plain name that a person
  would ask for.
- The user refused an option and gave no reason: ask once, in one short question.
  No answer: write `option — reason not given`. Never guess a reason.
- Add `(reopen if …)` only when the user or a source named the condition.
- Name the person in the row only when it was not the vault owner.
- Write only options that the chat or a source mentions. If there were none, write
  `none considered`. If you do not know, write `not recorded`. Both are good answers.
- Reversal: change the row in place. Put the old choice in Rejected with the reason
  and date. Add a first line to the old note: `Superseded by [[new note]] (date): what
  changed`. Do not change the rest of it.
- Anchor over 50 lines: move the rows of finished parts to
  `References/<Project> decisions.md`, in the same table, and link it from the anchor.

Before you propose something, read the whole decision table of the project. Then
search with two or three other words, including words for the problem. An old no is
not final: propose the option again when something changed. Name the old no, its
reason, and what is different now.

A hook checks each new row after the write and sends you what is missing.
`scribe.rb check --all` lists every row with a problem.

## Entities & mentions (people, projects, companies, topics)

Every entity referenced by `[[wikilink]]` more than twice deserves its own
note so `Backlinks.base` can list where it is mentioned, grouped by kind
(Daily / Meeting / Session / Reference).

- **Always wikilink** first mentions of people, projects, companies, tickets.
  Plain-text names are invisible to the base.
- **Entity note missing?** Create it from the matching template
  (`People Template.md`, `Project Template.md`, `Company Template.md`) — each
  already embeds `![[Backlinks.base]]`. People and projects live in
  `References/`. Fill `role`/`org`; leave unknowns blank.
- **Never** write a manual "mentioned in" list — the base does it.
- **Kind detection**: dailies need `type: daily` (template sets it); meetings
  are detected by `categories: [[Meetings]]`; sessions by folder.
- Case-insensitive link targets collide: `[[Control plane]]` and
  `[[Control Plane]]` are the same note — do not create both.

## Dictation flow

User says "I met my manager about X, we decided Y, I need to research Z":
1. Meeting note (shape above), people/topics linked.
2. Each action item → `scribe.rb todo add "research Z [due:YYYY-MM-DD if given]" "[[<meeting note>]]"`
   AND a `- [ ]` line inside the meeting note. Both places, always.
3. Real insight in there → offer an evergreen note, don't auto-create.

## Todos & reminders (pull-only — never nag unprompted)

- Add: `scribe.rb todo add "text" "[[source]]"` (+ mirror line in source note).
- User asks "what's due / remind me": `scribe.rb todo due`, relay output.
- User says done: `scribe.rb todo done "<substring>"` — then also check the
  mirrored `- [ ]` in the source note it names. Keep the two in sync.

## Automatic session note

The plugin records a chat by itself after every 10 messages the user typed, and
later passes add to the same note in the shape above and never rewrite its old
lines. It also records before a compaction and at the end of the chat, when 2 or more typed messages are not recorded yet. A reply that
comes after a compaction in the middle of a turn goes to the same note in a later
pass. It runs in the background: never ask the user whether to record, and never
announce it.

- Only typed messages count. Agent mail, automation runs, notifications, slash
  commands and worker sessions do not.
- The same budget and link rules apply. A chat with nothing worth keeping gets no note.
- When you write the session note yourself (the user asked, or `/scribe`), run
  `scribe.rb mark <session_id> "<note path>"` so the recorder updates that note
  and does not make a second one.
- It adds the `- Rejected:` line itself, only for an option that the user refused in
  their own typed words. Without a typed reason it writes `reason not given`.
- It writes only the session note and its lines in `index.md` and `log.md`. Project
  anchors, todos and evergreen notes stay your job.
- When the model fails the budget or link rules twice, the script corrects the draft
  itself. If that fails too, nothing is written and the next event tries again.
- Results and failures: `~/.claude/scribe/record.log`.
