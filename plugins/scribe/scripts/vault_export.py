#!/usr/bin/env python3
"""One-way export of marked vault notes to a zip, per profile.

  vault_export.py [--profile personal|internal] <command>

  status              marked notes (new/changed/unchanged/removed), unreviewed notes, unaliased links
  alias REAL ALIAS    add a name to the alias table; prints the alias in use (never changes one)
  draft PATH          personal: mechanical first pass of one note into out/ (aliases, frontmatter, links)
  skip PATH REASON    record that an unmarked note was reviewed and stays out (until it changes)
  check               personal: leak check over out/; every profile: secrets check
  pack                checks, zip, manifest, record hashes, print the run report
  selftest            run the built-in assertions

Profiles (selection rules in vault_export.json):
  personal  default. Notes marked `export: personal`. Aliasing and the leak check always run;
            no flag or config turns them off.
  internal  Notes marked `export: personal` or `export: internal`. Real names stay. Secrets check only.

Private files live in $VAULT_EXPORT_DIR (default ~/.claude/rules/local/vault-export):
aliases.tsv (real<TAB>alias), leak-patterns.txt (one case-insensitive regex per line),
and <profile>/state.json, <profile>/out/.
"""
import datetime, hashlib, json, os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path

VAULT = Path(os.environ.get("SCRIBE_VAULT", "~/Desktop/workspace/vault")).expanduser()
HOME = Path(os.environ.get("VAULT_EXPORT_DIR", "~/.claude/rules/local/vault-export")).expanduser()
ZIP_DIR = Path(os.environ.get("VAULT_EXPORT_ZIP_DIR", "~/Downloads")).expanduser()
HERE = Path(__file__).resolve().parent
PROFILES = json.loads((HERE / "vault_export.json").read_text())
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
LINK = re.compile(r"\[\[([^\]|#]+)")
KEEP_KEYS = ("type", "description", "tags")
LEAKS = [
    r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",  # emails
    # ponytail: ticket keys minus a short list of public standards; extend the list when a public term trips it
    r"\b(?!(?:UTF|SHA|ISO|CVE|TLS|AES|UTC|GMT)-\d)[A-Z][A-Z0-9]+-\d+\b",
]
SECRETS = [  # every profile
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"\bAKIA[0-9A-Z]{16}\b", r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"\bsk-[A-Za-z0-9_-]{20,}", r"\bglpat-[A-Za-z0-9_-]{20}",
    r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"]?[^\s'\"<>{}]{8,}",
    r"(?i)\b(?:postgres(?:ql)?|mysql|redis|mongodb|amqp)://[^\s:/@]+:[^\s@/]+@",
]


def lines(p):
    return [l for l in p.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")] if p.exists() else []


def aliases(home=HOME):
    pairs = [tuple(l.split("\t", 1)) for l in lines(home / "aliases.tsv")]
    return sorted(pairs, key=lambda p: -len(p[0]))  # longest first, so "Acme Pay" wins over "Acme"


def word(s):
    return r"(?<!\w)" + re.escape(s) + r"(?!\w)"


def alias_text(text, pairs):
    for real, alias in pairs:
        text = re.sub(word(real), lambda _: alias, text, flags=re.I)
    return text


def add_alias(real, alias, home=HOME):
    for r, a in aliases(home):
        if r.lower() == real.lower():
            return a
        if a.lower() == alias.lower():
            raise SystemExit(f"alias {alias!r} already stands for another name; pick another")
    home.mkdir(parents=True, exist_ok=True)
    with open(home / "aliases.tsv", "a") as f:
        f.write(f"{real}\t{alias}\n")
    return alias


def front(text):
    m = FRONT.match(text)
    return m.group(1) if m else ""


def mark_of(text):
    """`export: X` in frontmatter, or the line `# export: X` in a .base file."""
    m = re.search(r"^export:\s*(\w+)\s*$", front(text), re.M) or re.search(r"^# export: (\w+)$", text, re.M)
    return m and m.group(1)


def blocked(rel, text, prof):
    """Policy reason this note can never be exported under the profile, or None."""
    dirs = set(Path(rel).parts[:-1])
    if set(prof["never_dirs"]) & dirs:
        return "folder never leaves"
    if set(prof["type_exempt_dirs"]) & dirs:
        return None  # a template is structure: its type names what it makes, not what it is
    t = re.search(r"^type:\s*\"?([\w-]+)", front(text), re.M)
    if t and t.group(1) in prof["never_types"]:
        return f"type {t.group(1)} never leaves"
    if any(f"[[{c}]]" in front(text) for c in prof["never_categories"]):
        return "category never leaves"
    return None


def notes(vault, prof):
    for p in sorted(vault.rglob("*.md")) + sorted(vault.rglob("*.base")):
        rel = p.relative_to(vault)
        if not set(prof["never_dirs"]) & set(rel.parts):
            yield rel.as_posix(), p.read_text(errors="ignore")


def selected(vault, prof):
    return {r: t for r, t in notes(vault, prof) if mark_of(t) in prof["marks"] and not blocked(r, t, prof)}


def stem(rel):
    return (Path(rel).stem if rel.endswith(".md") else Path(rel).name).lower()


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def load_state(pdir):
    f = pdir / "state.json"
    return json.loads(f.read_text()) if f.exists() else {"notes": {}, "skipped": {}, "aliases": 0}


def save_state(pdir, state):
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "state.json").write_text(json.dumps(state, indent=1, sort_keys=True))


def out_name(rel, name, home):
    return alias_text(rel, aliases(home)) if name == "personal" else rel


def status(name="personal", vault=VAULT, home=HOME):
    """-> (rows, unreviewed, unaliased). Deletes outputs of removed notes and of renamed outputs."""
    prof, pdir = PROFILES[name], home / name
    state, out = load_state(pdir), pdir / "out"
    all_notes, marked = dict(notes(vault, prof)), selected(vault, prof)
    stems = {stem(r) for r in marked}
    known = {x.lower() for pair in aliases(home) for x in pair}
    rows, unaliased = [], set()
    for rel, text in marked.items():
        o, old = out_name(rel, name, home), state["notes"].get(rel)
        kind = "new" if not old else "unchanged" if (old["hash"], old["out"]) == (sha(text), o) else "changed"
        if old and old["out"] != o:
            (out / old["out"]).unlink(missing_ok=True)  # alias or title changed: the old name must not ship
        rows.append((kind, rel, o))
        if name == "personal":
            unaliased |= {t.strip() for t in LINK.findall(text) if t.strip().split("/")[-1].lower() not in stems | known}
    for rel in set(state["notes"]) - set(marked):
        (out / state["notes"][rel]["out"]).unlink(missing_ok=True)
        rows.append(("removed", rel, state["notes"][rel]["out"]))
    unreviewed = [r for r, t in all_notes.items() if r not in marked and not blocked(r, t, prof)
                  and state["skipped"].get(r, {}).get("hash") != sha(t)]
    return rows, unreviewed, sorted(unaliased)


def skip(rel, reason, name="personal", vault=VAULT, home=HOME):
    state = load_state(home / name)
    state["skipped"][rel] = {"hash": sha((vault / rel).read_text(errors="ignore")), "reason": reason}
    save_state(home / name, state)


def strip_mark(text):
    text = re.sub(r"^# export: \w+\n", "", text, flags=re.M)
    m = FRONT.match(text)
    if not m:
        return text
    fm = "\n".join(l for l in m.group(1).splitlines() if not re.match(r"export:", l))
    return ("---\n" + fm + "\n---\n" if fm.strip() else "") + text[m.end():]


def draft(rel, vault=VAULT, home=HOME):
    """Personal: mechanical first pass into out/: aliases, frontmatter trim, links. The skill then generalizes it."""
    prof, pairs, text = PROFILES["personal"], aliases(home), (vault / rel).read_text()
    exported = {stem(r) for r in selected(vault, prof)}
    structure = rel.startswith(("Templates/", "Categories/")) or rel.endswith(".base")
    body = strip_mark(text)
    m = FRONT.match(body)
    if m and not structure:
        keep, on = [], False
        for l in m.group(1).splitlines():
            if not l.startswith((" ", "\t", "-")):
                on = l.split(":", 1)[0] in KEEP_KEYS
            if on:
                keep.append(l)
        body = ("---\n" + "\n".join(keep) + "\n---\n" if keep else "") + body[m.end():]

    def link(m):
        bang, target, rest = m.group(1), m.group(2), m.group(3) or ""
        label = rest.split("|", 1)[1] if "|" in rest else None
        if target.strip().split("/")[-1].lower() in exported | {""}:  # [[Folder/Note]] counts as [[Note]]
            return m.group(0)
        if bang:
            return ""
        return target if not label or alias_text(target, pairs) != target else label  # an aliased name beats its label
    body = re.sub(r"(!?)\[\[([^\]|#]*)([^\]]*)\]\]", link, body)
    out = home / "personal/out" / alias_text(rel, pairs)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(alias_text(body, pairs))
    return out


def scan(out, pats):
    hits = []
    for f in sorted(out.rglob("*")):
        if f.is_file():
            rel = f.relative_to(out).as_posix()
            for n, line in enumerate([rel] + f.read_text(errors="ignore").splitlines()):
                hits += [f"{rel}:{n}: {m.group(0)!r} ({p.pattern})" for p in pats for m in [p.search(line)] if m]
    return hits


def check(name="personal", home=HOME):
    pats = [re.compile(p) for p in SECRETS]
    if name == "personal":  # not configurable: the personal profile always runs the leak check
        pats += [re.compile(word(r), re.I) for r, _ in aliases(home)]
        pats += [re.compile(p) for p in LEAKS] + [re.compile(p, re.I) for p in lines(home / "leak-patterns.txt")]
    return scan(home / name / "out", pats)


def pack(name="personal", vault=VAULT, home=HOME, zip_dir=ZIP_DIR, export_id=None):
    prof, pdir = PROFILES[name], home / name
    out, state = pdir / "out", load_state(pdir)
    marked = selected(vault, prof)
    want = {r: out_name(r, name, home) for r in marked}
    if name != "personal":  # no rewrite: the output is the note minus its mark
        for r, o in want.items():
            (out / o).parent.mkdir(parents=True, exist_ok=True)
            (out / o).write_text(strip_mark(marked[r]))
    # an output older than its source was not rewritten after the last edit
    missing = [o for r, o in want.items() if not (out / o).exists()
               or (out / o).stat().st_mtime < (vault / r).stat().st_mtime]
    if missing:
        return 1, ["not rewritten yet (run status, then rewrite):"] + missing
    if out.exists():
        for f in [f for f in out.rglob("*") if f.is_file() and f.relative_to(out).as_posix() not in want.values()]:
            f.unlink()  # orphans from renamed aliases or removed marks; never zipped
    hits = check(name, home)
    if hits:
        return 1, ["LEAK, export blocked:"] + hits
    zip_dir.mkdir(parents=True, exist_ok=True)
    eid = export_id or int(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S"))
    z = zip_dir / f"vault-export-{name}-{eid}.zip"
    # keyed by output path: a source path can hold a real name
    manifest = {"id": eid, "profile": name, "notes": {o: sha(marked[r]) for r, o in sorted(want.items(), key=lambda x: x[1])}}
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for o in sorted(want.values()):
            zf.write(out / o, "Work/" + o)
        zf.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        zf.write(HERE / "vault-import.sh", "import.sh")
        zf.writestr("IMPORT.md", (HERE.parent / "skills/vault-export/IMPORT.md").read_text().replace("{profile}", name))
    pairs = aliases(home)
    new_aliases = len(pairs) - state.get("aliases", 0) if name == "personal" else 0
    state.update(notes={r: {"hash": sha(marked[r]), "out": o} for r, o in want.items()},
                 aliases=len(pairs) if name == "personal" else 0)
    save_state(pdir, state)
    all_notes = dict(notes(vault, prof))
    skipped = [f"  {r}: {s['reason']}" for r, s in sorted(state["skipped"].items()) if r in all_notes]
    return 0, [str(z), f"profile: {name}", f"exported: {len(want)}", f"skipped: {len(skipped)}", *skipped,
               f"new aliases: {new_aliases} (table: {len(pairs)})" if name == "personal" else "aliases: none (internal)",
               "leak check: clean" if name == "personal" else "leak check: off (internal); secrets check: clean"]


def selftest():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        vault, home, zd = t / "v", t / "h", t / "z"
        for d in (vault / "Notes", vault / "Daily", vault / "Templates", home / "personal/out/Notes"):
            d.mkdir(parents=True)
        (home / "aliases.tsv").write_text("# real\talias\nAcme\tthe company\n")
        (home / "leak-patterns.txt").write_text(r"\bintra\.example\b" + "\n")  # case-insensitive
        assert add_alias("Acme Pay", "the payments app", home) == "the payments app"
        assert add_alias("acme pay", "something else", home) == "the payments app"  # same name, same alias
        add_alias("Jane Roe", "Colleague A", home)
        try:
            add_alias("John Doe", "colleague a", home)
            raise AssertionError("duplicate alias accepted")
        except SystemExit:
            pass
        p = aliases(home)
        assert alias_text("acme pay and Acme, not Acmeish", p) == "the payments app and the company, not Acmeish"
        mk = "---\ntype: evergreen\nexport: personal\n---\n"
        src = vault / "Notes/Acme Pay retries.md"
        src.write_text(mk + "Ask [[Jane Roe]] about [[Bob]].\n")
        (vault / "Notes/1on1.md").write_text("---\ntype: meeting\nexport: personal\n---\nAcme\n")  # policy blocks
        (vault / "Daily/d.md").write_text(mk + "x\n")  # folder blocks
        (vault / "Notes/idea.md").write_text("---\ntype: idea\n---\nmaybe\n")
        (vault / "Templates/People Template.md").write_text("---\ntype: person\n---\n")
        P = PROFILES["personal"]
        assert blocked("Templates/People Template.md", "---\ntype: person\n---\n", P) is None
        assert mark_of("# export: personal\nfilters:\n") == "personal" and not mark_of("export: personal\n")
        rows, unrev, un = status("personal", vault, home)
        assert rows == [("new", "Notes/Acme Pay retries.md", "Notes/the payments app retries.md")], rows
        assert unrev == ["Notes/idea.md", "Templates/People Template.md"] and un == ["Bob"], (unrev, un)
        skip("Notes/idea.md", "company-only", "personal", vault, home)
        skip("Templates/People Template.md", "empty", "personal", vault, home)
        assert status("personal", vault, home)[1] == []
        assert pack("personal", vault, home, zd)[0] == 1  # nothing rewritten yet
        src.write_text("---\ntype: evergreen\nexport: personal\nproject:\n  - \"[[Acme Pay]]\"\n---\n"
                       "Ask [[Jane Roe|Jane]] about [[Acme Pay retries]] and [[Bob]]. ![[Secret.base]]\n")
        d = draft("Notes/Acme Pay retries.md", vault, home).read_text()
        assert d == "---\ntype: evergreen\n---\nAsk Colleague A about [[the payments app retries]] and Bob. \n", d
        o = home / "personal/out/Notes/the payments app retries.md"
        for leak in ["Ask jane roe.", "See ABC-123.", "mail a@b.io", "host Intra.Example", "[[Acme]]",
                     "password: hunter2hunter2", "-----BEGIN RSA PRIVATE KEY-----"]:
            o.write_text(leak)
            assert check("personal", home), leak
        o.write_text("Ask [[Colleague A]]. Encode UTF-8, hash SHA-256. Set password: <yours>.")
        assert check("personal", home) == [], check("personal", home)
        code, msg = pack("personal", vault, home, zd, export_id=20260101000000)
        assert code == 0 and "skipped: 2" in msg and "new aliases: 3 (table: 3)" in msg, msg
        zf = zipfile.ZipFile(msg[0])
        assert msg[0].endswith("vault-export-personal-20260101000000.zip")
        assert sorted(zf.namelist()) == ["IMPORT.md", "Work/Notes/the payments app retries.md", "import.sh", "manifest.json"]
        assert json.loads(zf.read("manifest.json"))["profile"] == "personal" and b"personal" in zf.read("IMPORT.md")
        # import side: same zip twice = no change, older zip refused, notes outside Work/ untouched, no profile mix
        pv = t / "personal"
        (pv / "Work").mkdir(parents=True)
        (pv / "mine.md").write_text("personal")
        (pv / "Work/stale.md").write_text("from an older import")

        def imp(zpath):
            d = Path(tempfile.mkdtemp(dir=t))
            zipfile.ZipFile(zpath).extractall(d)
            return subprocess.run(["sh", str(d / "import.sh"), str(pv)], capture_output=True, text=True)
        r = imp(msg[0])
        assert r.returncode == 1 and "no import made it" in r.stderr, r  # a hand-made Work/ is never replaced
        (pv / "Work/stale.md").unlink()
        (pv / "Work").rmdir()
        r = imp(msg[0])
        assert r.returncode == 0 and "imported personal export 20260101000000" in r.stdout, r
        assert sorted(p.name for p in (pv / "Work").rglob("*")) == [".export-manifest.json", "Notes", "the payments app retries.md"]
        before = {p: p.stat().st_mtime_ns for p in pv.rglob("*")}
        r = imp(msg[0])
        assert r.returncode == 0 and "no change" in r.stdout and before == {p: p.stat().st_mtime_ns for p in pv.rglob("*")}
        r = imp(pack("personal", vault, home, zd, export_id=20250101000000)[1][0])
        assert r.returncode == 1 and "refused" in r.stderr, r
        assert (pv / "mine.md").read_text() == "personal" and sorted(p.name for p in pv.iterdir()) == ["Work", "mine.md"]
        # unchanged, changed (output older than source), removed
        assert status("personal", vault, home)[0][0][0] == "unchanged"
        os.utime(o, (0, 0))
        src.write_text(mk + "edited\n")
        assert status("personal", vault, home)[0][0][0] == "changed" and pack("personal", vault, home, zd)[0] == 1
        src.write_text("no mark\n")
        assert status("personal", vault, home)[0] == [("removed", "Notes/Acme Pay retries.md", "Notes/the payments app retries.md")]
        # internal: real names stay, meetings allowed, no leak check, secrets still block, no mixing on import
        (vault / "Notes/1on1.md").write_text("---\ntype: meeting\nexport: internal\n---\nAcme with Jane Roe, ABC-123\n")
        code, msg = pack("internal", vault, home, zd, export_id=20270101000000)
        assert code == 0 and "profile: internal" in msg, msg
        zf = zipfile.ZipFile(msg[0])
        assert zf.read("Work/Notes/1on1.md") == b"---\ntype: meeting\n---\nAcme with Jane Roe, ABC-123\n"
        r = imp(msg[0])
        assert r.returncode == 1 and "profile" in r.stderr, r
        (vault / "Notes/1on1.md").write_text("---\nexport: internal\n---\nAKIAABCDEFGHIJKLMNOP\n")
        assert pack("internal", vault, home, zd)[0] == 1
    print("selftest OK")


if __name__ == "__main__":
    a = sys.argv[1:]
    name = "personal"
    if a[:1] == ["--profile"]:
        name, a = a[1], a[2:]
    if name not in PROFILES:
        sys.exit(f"unknown profile {name!r}; known: {', '.join(PROFILES)}")
    a = a or [""]
    if a[0] == "status":
        rows, unrev, un = status(name)
        for r in rows:
            print("%-9s %s -> %s" % r)
        print(f"unreviewed ({len(unrev)}):", *unrev, sep="\n  ")
        if name == "personal":
            print("links with no alias and no exported note:", ", ".join(un) or "none")
    elif a[0] == "alias" and len(a) == 3:
        print(add_alias(a[1], a[2]))
    elif a[0] == "draft" and len(a) == 2 and name == "personal":
        print(draft(a[1]))
    elif a[0] == "skip" and len(a) == 3:
        skip(a[1], a[2], name)
    elif a[0] == "check":
        hits = check(name)
        print("\n".join(hits) or "check: clean")
        sys.exit(1 if hits else 0)
    elif a[0] == "pack":
        code, msg = pack(name)
        print("\n".join(msg))
        sys.exit(code)
    elif a[0] == "selftest":
        selftest()
    else:
        sys.exit(__doc__)
