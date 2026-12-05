#!/usr/bin/env python3
"""One-way export of marked vault notes to a zip, per profile.

  vault_export.py [--profile personal|internal] <command>

  status              marked notes (new/changed/unchanged/removed), unreviewed notes, unaliased links
  alias REAL ALIAS    add a name to the alias table; ALIAS "=" marks a public name kept as is.
                      Prints the alias in use; never changes one.
  draft PATH          personal: mechanical first pass of one note into out/ (aliases, frontmatter, links);
                      a linked name with no alias gets one auto-assigned
  skip PATH REASON    record that an unmarked note was reviewed and stays out (until it changes)
  check               personal: leak check over out/; every profile: secrets check
  pack                checks, zip, manifest, record hashes, print the run report
  selftest            run the built-in assertions

Profiles (selection rules in vault_export.json):
  personal  default. Notes marked `export: personal`. Aliasing and the leak check always run and fail
            closed; no flag, config or env var turns them off.
  internal  Notes marked `export: personal` or `export: internal`. Real names stay. Secrets check only.

Private files live in ~/.claude/rules/local/vault-export (fixed path): aliases.tsv (real<TAB>alias),
leak-patterns.txt (one case-insensitive regex per line), public-hosts.txt (hosts URLs may point to),
and <profile>/state.json, <profile>/out/.
"""
import datetime, hashlib, json, os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path

VAULT = Path(os.environ.get("SCRIBE_VAULT", "~/Desktop/workspace/vault")).expanduser()
# fixed on purpose: an env knob could point the leak check at an empty table
HOME = Path("~/.claude/rules/local/vault-export").expanduser()
ZIP_DIR = Path(os.environ.get("VAULT_EXPORT_ZIP_DIR", "~/Downloads")).expanduser()
HERE = Path(__file__).resolve().parent
PROFILES = json.loads((HERE / "vault_export.json").read_text())
PUBLIC = "="  # alias value for a public name: kept as is, not scanned
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
LINK = re.compile(r"\[\[([^\]|#]+)")
KEEP_KEYS = ("type", "description", "tags")
SKIP_DIRS = {".obsidian", ".git", ".trash"}
LEAKS = [
    r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",  # emails
    # ponytail: ticket keys minus a short list of public standards; extend the list when a public term trips it
    r"\b(?!(?:UTF|SHA|ISO|CVE|TLS|AES|UTC|GMT|GPT)-\d)[A-Z][A-Z0-9]+-\d+\b",
    r"(?i)\b(?:[\w-]+\.)+(?:internal|local|corp|lan|intranet|intra)\b",  # internal host names
    # private IPv4, all four octets, so a version such as 10.15.7 does not match
    r"(?<![\d.])(?:(?:10|127)(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})(?![\d.]*\d)",
]
# a bare host allows the host and its subdomains; host/path allows only that path prefix.
# github.com is not public as a whole: an org path ships the org name, so orgs are listed one by one.
PUBLIC_HOSTS = ["wikipedia.org", "arxiv.org", "github.com/anthropics", "nist.gov", "medium.com", "reddit.com",
                "stackoverflow.com", "mozilla.org", "python.org", "ruby-doc.org", "rubyonrails.org",
                "anthropic.com", "claude.com", "obsidian.md", "example.com"]
SECRETS = [  # every profile
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"\bAKIA[0-9A-Z]{16}\b", r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"\bsk-[A-Za-z0-9_-]{20,}", r"\bglpat-[A-Za-z0-9_-]{20}",
    r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"]?[^\s'\"<>{}]{8,}",
    r"(?i)\b(?:postgres(?:ql)?|mysql|redis|mongodb|amqp)://[^\s:/@]+:[^\s@/]+@",
]


def lines(p):
    return [l for l in p.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")] if p.exists() else []


def aliases(home=HOME):
    return [tuple(l.split("\t", 1)) for l in lines(home / "aliases.tsv")]


def public(home=HOME):
    return {r.lower() for r, a in aliases(home) if a == PUBLIC}


def word(s):
    return r"(?<!\w)" + re.escape(s) + r"(?!\w)"


def alias_text(text, pairs):
    """One pass, longest name first, so an alias is never itself rewritten."""
    m = {r.lower(): a for r, a in pairs if a != PUBLIC}
    if not m:
        return text
    rx = re.compile("|".join(word(r) for r in sorted(m, key=len, reverse=True)), re.I)
    return rx.sub(lambda x: m[x.group(0).lower()], text)


def add_alias(real, alias, home=HOME):
    rows = aliases(home)
    for r, a in rows:
        if r.lower() == real.lower():
            return a  # same name, same alias, forever
    if alias != PUBLIC:
        if any(a.lower() == alias.lower() for _, a in rows):
            raise SystemExit(f"alias {alias!r} already stands for another name; pick another")
        if any(re.search(word(r), alias, re.I) for r, a in rows + [(real, "")] if a != PUBLIC):
            raise SystemExit(f"alias {alias!r} contains a real name; pick another")
        if any(a != PUBLIC and re.search(word(real), a, re.I) for _, a in rows):
            raise SystemExit(f"{real!r} appears inside an existing alias, so it cannot be aliased. If it is a public "
                             f"word, run: alias {real!r} \"=\"; otherwise rename the note or that alias")
    home.mkdir(parents=True, exist_ok=True)
    with open(home / "aliases.tsv", "a") as f:
        f.write(f"{real}\t{alias}\n")
    return alias


def letters(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def auto_alias(real, prefix, home=HOME):
    used = {a for _, a in aliases(home)}
    i = 0
    while f"{prefix} {letters(i)}" in used:
        i += 1
    return add_alias(real, f"{prefix} {letters(i)}", home)


def front(text):
    m = FRONT.match(text)
    return m.group(1) if m else ""


def types(fm):
    """type: x | type: 'x' | type: [x, y] | type:\\n  - x"""
    m = re.search(r"^type:[ \t]*(.*)((?:\n[ \t]*-[ \t].*)*)", fm, re.M)
    if not m:
        return set()
    vals = [m.group(1)] + re.findall(r"-[ \t]+(.*)", m.group(2))
    return {p.strip().strip("'\"").lower() for v in vals for p in v.strip().strip("[]").split(",") if p.strip()}


def mark_of(text):
    """`export: X` in frontmatter, or the line `# export: X` in a .base file."""
    m = re.search(r"^export:\s*(\w+)\s*$", front(text), re.M) or re.search(r"^# export: (\w+)$", text, re.M)
    return m and m.group(1)


def lowset(xs):
    return {x.lower() for x in xs}


def blocked(rel, text, prof):
    """Policy reason this note can never be exported under the profile, or None."""
    dirs = lowset(Path(rel).parts[:-1])
    if lowset(prof["never_dirs"]) & dirs:
        return "folder never leaves"
    if lowset(prof["type_exempt_dirs"]) & dirs:
        return None  # a template is structure: its type names what it makes, not what it is
    fm = front(text)
    t = types(fm) & lowset(prof["never_types"])
    if t:
        return f"type {t.pop()} never leaves"
    if any(f"[[{c.lower()}]]" in fm.lower() for c in prof["never_categories"]):
        return "category never leaves"
    return None


def notes(vault, prof=None):
    skip = SKIP_DIRS | lowset(prof["never_dirs"] if prof else [])
    for p in sorted(vault.rglob("*.md")) + sorted(vault.rglob("*.base")):
        rel = p.relative_to(vault)
        if not skip & lowset(rel.parts):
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
    """-> (rows, unreviewed, unaliased). Read only; pack removes stale outputs."""
    prof, state = PROFILES[name], load_state(home / name)
    all_notes, marked = dict(notes(vault, prof)), selected(vault, prof)
    stems = {stem(r) for r in marked}
    known = {x.lower() for pair in aliases(home) for x in pair}
    rows, unaliased = [], set()
    for rel, text in marked.items():
        o, old = out_name(rel, name, home), state["notes"].get(rel)
        kind = "new" if not old else "unchanged" if (old["hash"], old["out"]) == (sha(text), o) else "changed"
        rows.append((kind, rel, o))
        if name == "personal":
            unaliased |= {t.strip() for t in LINK.findall(text) if t.strip().split("/")[-1].lower() not in stems | known}
    rows += [("removed", r, state["notes"][r]["out"]) for r in sorted(set(state["notes"]) - set(marked))]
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
    prof, text = PROFILES["personal"], (vault / rel).read_text()
    exported = {stem(r) for r in selected(vault, prof)} | {""}
    kinds = {stem(r): types(front(t)) for r, t in notes(vault)}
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

    known = {r.lower() for r, _ in aliases(home)} | public(home) | exported
    stuck = sorted({n for n in (t.strip().split("/")[-1] for t in LINK.findall(body)) if n.lower() not in known
                    and any(a != PUBLIC and re.search(word(n), a, re.I) for _, a in aliases(home))})
    if stuck:  # refuse before any auto-alias, so a refused draft leaves the table as it was
        raise SystemExit(f"draft refused: {', '.join(stuck)} appear inside existing aliases. For a public word run "
                         f"alias \"<name>\" \"=\"; otherwise rename the alias or the note.")

    def link(m):
        bang, target = m.group(1), m.group(2).strip()
        name = target.split("/")[-1]
        if name.lower() in exported or name.lower() in public(home):
            return m.group(0)
        if bang:
            return ""
        if name.lower() not in {r.lower() for r, _ in aliases(home)}:
            auto_alias(name, "Colleague" if "person" in kinds.get(name.lower(), set()) else "Topic", home)
        return name  # the label is dropped: the aliased target is what ships
    body = re.sub(r"(!?)\[\[([^\]|#]*)([^\]]*)\]\]", link, body)
    pairs = aliases(home)
    out = home / "personal/out" / alias_text(rel, pairs)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(alias_text(body, pairs))
    return out


URL = re.compile(r"(?i)(?:https?://|(?<![\w./@-])(?=(?:[a-z0-9-]+\.){2,}[a-z]{2,}/|github\.com/))"
                 r"([^\s)>\]\"'`]+)")


def url_hits(line, allow):
    """URLs (with or without a scheme) whose host/path is not on the allow list."""
    bad = []
    for m in URL.finditer(line):
        where = m.group(1).lower().split("@")[-1]
        host = re.split(r"[:/?#]", where, maxsplit=1)[0]
        path = host + "/" + where[len(host):].lstrip(":0123456789").lstrip("/")
        if not any((path + "/").startswith(a.rstrip("/") + "/") if "/" in a else host == a or host.endswith("." + a)
                   for a in allow):
            bad.append(m.group(0))
    return bad


def scan(out, pats, allow=None):
    hits = []
    for f in sorted(out.rglob("*")):
        if f.is_file():
            rel = f.relative_to(out).as_posix()
            for n, line in enumerate([rel] + f.read_text(errors="ignore").splitlines()):
                hits += [f"{rel}:{n}: {m.group(0)!r} ({p.pattern[:60]})" for p in pats for m in [p.search(line)] if m]
                if allow is not None:
                    hits += [f"{rel}:{n}: {u!r} (URL to a host not in public-hosts.txt)" for u in url_hits(line, allow)]
    return hits


def check(name="personal", home=HOME, vault=VAULT):
    pats = [re.compile(p) for p in SECRETS]
    if name == "personal":  # not configurable: the personal profile always runs the leak check, fail closed
        rows, extra = aliases(home), lines(home / "leak-patterns.txt")
        if not [r for r, a in rows if a != PUBLIC] or not extra:
            return [f"fail closed: {home}/aliases.tsv and leak-patterns.txt must both have entries"]
        pub = public(home)
        exported = {stem(r) for r in selected(vault, PROFILES["personal"])}
        # every title of a note that stays behind, people and sessions included
        titles = {stem(r) for r, _ in notes(vault) if r.endswith(".md")} - exported - pub
        names = [r for r, a in rows if a != PUBLIC] + sorted(titles)
        pats.append(re.compile("|".join(word(n) for n in sorted(set(map(str.lower, names)), key=len, reverse=True)), re.I))
        pats += [re.compile(p) for p in LEAKS] + [re.compile(p, re.I) for p in extra]
        allow = [h.lower().strip() for h in PUBLIC_HOSTS + lines(home / "public-hosts.txt")]
        return scan(home / name / "out", pats, allow)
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
    hits = check(name, home, vault)
    if hits:
        return 1, ["LEAK, export blocked:"] + hits
    zip_dir.mkdir(parents=True, exist_ok=True)
    eid = export_id or int(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S"))
    z = zip_dir / f"vault-export-{name}-{eid}.zip"
    tmp = z.with_suffix(".zip.tmp")
    # keyed by output path: a source path can hold a real name
    manifest = {"id": eid, "profile": name, "notes": {o: sha(marked[r]) for r, o in sorted(want.items(), key=lambda x: x[1])}}
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for o in sorted(want.values()):
            zf.write(out / o, "Work/" + o)
        zf.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        zf.write(HERE / "vault-import.sh", "import.sh")
        zf.writestr("IMPORT.md", (HERE.parent / "skills/vault-export/IMPORT.md").read_text().replace("{profile}", name))
    tmp.rename(z)  # a failed write never leaves a valid-looking zip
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
        for d in (vault / "Notes", vault / "Daily", vault / "References", vault / "Templates", home / "personal/out/Notes"):
            d.mkdir(parents=True)
        # fail closed: no alias table, no leak patterns
        assert check("personal", home, vault)[0].startswith("fail closed"), "empty table must block"
        (home / "aliases.tsv").write_text("# real\talias\nAcme\tthe company\n")
        assert check("personal", home, vault)[0].startswith("fail closed"), "empty patterns must block"
        (home / "leak-patterns.txt").write_text(r"\bintra\.example\b" + "\n")  # case-insensitive
        # alias table: same name same alias, order-independent lookup, no alias that holds a real name
        assert add_alias("Acme Pay", "the payments app", home) == "the payments app"
        assert add_alias("Robert Smith", "Colleague B", home) == "Colleague B"
        add_alias("Jane Roe", "Colleague A", home)
        assert add_alias("jane roe", "Colleague B", home) == "Colleague A"  # prints the alias in use
        for real, alias in [("John Doe", "colleague a"), ("John Doe", "the Acme team"), ("payments", "x")]:
            try:
                add_alias(real, alias, home)
                raise AssertionError(f"accepted {real} -> {alias}")
            except SystemExit:
                pass
        add_alias("Wikipedia", "=", home)
        add_alias("Rails", "=", home)
        assert add_alias("Acme Gem", "the Rails gem", home) == "the Rails gem"  # a public word inside an alias is fine
        p = aliases(home)
        assert alias_text("acme pay and Acme, not Acmeish; Wikipedia", p) == "the payments app and the company, not Acmeish; Wikipedia"
        # blocked(): quoted, listed and inline-list types, any folder case
        P = PROFILES["personal"]
        for fm in ["type: 'meeting'", "type:\n  - meeting", "type: [idea, daily]", 'type: "Person"']:
            assert blocked("Notes/x.md", f"---\n{fm}\n---\n", P), fm
        assert blocked("daily/x.md", "", P) and blocked("Templates/People Template.md", "---\ntype: person\n---\n", P) is None
        assert mark_of("# export: personal\nfilters:\n") == "personal" and not mark_of("export: personal\n")
        mk = "---\ntype: evergreen\nexport: personal\n---\n"
        src = vault / "Notes/Acme Pay retries.md"
        src.write_text(mk + "Ask [[Jane Roe]] about [[Bob]].\n")
        (vault / "Notes/1on1.md").write_text("---\ntype: meeting\nexport: personal\n---\nAcme\n")  # policy blocks
        (vault / "Daily/2026-01-01 0500.md").write_text(mk + "x\n")  # folder blocks
        (vault / "Notes/idea.md").write_text("---\ntype: idea\n---\nmaybe\n")
        (vault / "References/Rob Stone.md").write_text("---\ntype: person\n---\n")
        (vault / "Templates/People Template.md").write_text("---\ntype: person\n---\n")
        rows, unrev, un = status("personal", vault, home)
        assert rows == [("new", "Notes/Acme Pay retries.md", "Notes/the payments app retries.md")], rows
        assert unrev == ["Notes/idea.md", "Templates/People Template.md"] and un == ["Bob"], (unrev, un)
        skip("Notes/idea.md", "company-only", "personal", vault, home)
        skip("Templates/People Template.md", "empty", "personal", vault, home)
        assert status("personal", vault, home)[1] == []
        assert pack("personal", vault, home, zd)[0] == 1  # nothing rewritten yet
        # a link title that sits inside an alias: draft refuses before it changes the table
        (vault / "Notes/payments.md").write_text("---\ntype: idea\n---\n")
        src.write_text(mk + "See [[payments]] and [[Zed]].\n")
        before = (home / "aliases.tsv").read_text()
        try:
            draft("Notes/Acme Pay retries.md", vault, home)
            raise AssertionError("draft accepted a name inside an alias")
        except SystemExit as e:
            assert "payments" in str(e) and (home / "aliases.tsv").read_text() == before, e
        (vault / "Notes/payments.md").unlink()
        # Important 1: every link target goes through the table; unknown names get an alias on the spot
        src.write_text("---\ntype: evergreen\nexport: personal\nproject:\n  - \"[[Acme Pay]]\"\n---\n"
                       "Ask [[Jane Roe|Jane]] about [[Acme Pay retries]], [[Rob Stone|Rob]], [[Bob]] and "
                       "[[Wikipedia]]. ![[Secret.base]]\n")
        d = draft("Notes/Acme Pay retries.md", vault, home).read_text()
        assert d == ("---\ntype: evergreen\n---\nAsk Colleague A about [[the payments app retries]], Colleague C, "
                     "Topic A and [[Wikipedia]]. \n"), d
        assert add_alias("Bob", "other", home) == "Topic A" and add_alias("Rob Stone", "x", home) == "Colleague C"
        o = home / "personal/out/Notes/the payments app retries.md"
        # leaks, Important 1 (title of a note that stays), Important 4 (internal URL and host)
        for leak in ["Ask jane roe.", "See ABC-123.", "mail a@b.io", "host Intra.Example", "[[Acme]]",
                     "password: hunter2hunter2", "-----BEGIN RSA PRIVATE KEY-----", "as idea says",
                     "Rob Stone said", "[docs](https://wiki.corp.example/x)", "curl http://10.0.3.7:8080",
                     "db.internal is slow", "see https://evil-wikipedia.org.attacker.io/x",
                     "https://github.com/acme-private/billing/pull/412", "github.com/acme-private/billing",
                     "tracker.acmecorp.io/browse/X", "wiki.acmecorp.io/runbooks", "ssh 192.168.1.20"]:
            o.write_text(leak)
            assert check("personal", home, vault), leak
        o.write_text("Ask [[Colleague A]]. Encode UTF-8, hash SHA-256. Set password: <yours>. "
                     "See https://en.wikipedia.org/wiki/X and [[Wikipedia]], https://github.com/anthropics/x. "
                     "Runs on macOS 10.15.7 with GPT-4; mirrors old.reddit.com and safereddit.com; edit rl.py.")
        assert check("personal", home, vault) == [], check("personal", home, vault)
        code, msg = pack("personal", vault, home, zd, export_id=20260101000000)
        assert code == 0 and "skipped: 2" in msg, msg
        zf = zipfile.ZipFile(msg[0])
        assert msg[0].endswith("vault-export-personal-20260101000000.zip") and not list(zd.glob("*.tmp"))
        assert sorted(zf.namelist()) == ["IMPORT.md", "Work/Notes/the payments app retries.md", "import.sh", "manifest.json"]
        assert json.loads(zf.read("manifest.json"))["profile"] == "personal" and b"personal" in zf.read("IMPORT.md")
        # import side
        pv = t / "personal"
        (pv / "Work").mkdir(parents=True)
        (pv / "mine.md").write_text("personal")
        (pv / "Work/stale.md").write_text("hand-made")

        def imp(zpath, vault_dir=pv, manifest=None, extra=()):
            d = Path(tempfile.mkdtemp(dir=t))
            zipfile.ZipFile(zpath).extractall(d)
            if manifest:
                (d / "manifest.json").write_text(manifest)
            return subprocess.run(["sh", str(d / "import.sh"), str(vault_dir), *extra],
                                  capture_output=True, text=True)
        r = imp(msg[0])
        assert r.returncode == 1 and "no import made it" in r.stderr, r  # a hand-made Work/ is never replaced
        (pv / "Work/stale.md").unlink()
        (pv / "Work").rmdir()
        assert imp(msg[0], extra=["internal"]).returncode == 2  # no argument can choose the profile
        r = imp(msg[0])
        assert r.returncode == 0 and "imported personal export 20260101000000" in r.stdout, r
        assert sorted(p.name for p in (pv / "Work").rglob("*")) == [".export-manifest.json", "Notes", "the payments app retries.md"]
        before = {p: p.stat().st_mtime_ns for p in pv.rglob("*")}
        r = imp(msg[0])
        assert r.returncode == 0 and "no change" in r.stdout and before == {p: p.stat().st_mtime_ns for p in pv.rglob("*")}
        r = imp(pack("personal", vault, home, zd, export_id=20250101000000)[1][0])
        assert r.returncode == 1 and "refused" in r.stderr, r
        r = imp(msg[0], manifest='{\n "id": "v2-5",\n "profile": "personal"\n}')
        assert r.returncode == 1 and "not a number" in r.stderr, r
        assert (pv / "mine.md").read_text() == "personal" and sorted(p.name for p in pv.iterdir()) == ["Work", "mine.md"]
        # unchanged, changed (output older than source), removed
        assert status("personal", vault, home)[0][0][0] == "unchanged"
        os.utime(o, (0, 0))
        src.write_text(mk + "edited\n")
        assert status("personal", vault, home)[0][0][0] == "changed" and pack("personal", vault, home, zd)[0] == 1
        src.write_text("no mark\n")
        assert status("personal", vault, home)[0] == [("removed", "Notes/Acme Pay retries.md", "Notes/the payments app retries.md")]
        # internal: real names stay, meetings allowed, no leak check, secrets still block
        (vault / "Notes/1on1.md").write_text("---\ntype: meeting\nexport: internal\n---\nAcme with Jane Roe, ABC-123\n")
        code, msg = pack("internal", vault, home, zd, export_id=20270101000000)
        assert code == 0 and "profile: internal" in msg, msg
        assert zipfile.ZipFile(msg[0]).read("Work/Notes/1on1.md") == b"---\ntype: meeting\n---\nAcme with Jane Roe, ABC-123\n"
        # an internal zip lands only in a vault a human marked internal; no marker = personal, fresh vault included
        fresh = t / "fresh"
        fresh.mkdir()
        for target in (pv, fresh):
            r = imp(msg[0], target)
            assert r.returncode == 1 and "accepts personal exports only" in r.stderr, (target, r)
        assert list(fresh.iterdir()) == []
        (fresh / ".vault-export-profile").write_text("Internal\n")  # anything but personal|internal: refused
        assert imp(msg[0], fresh).returncode == 1
        (fresh / ".vault-export-profile").write_text("internal\n")
        r = imp(msg[0], fresh)
        assert r.returncode == 0 and "imported internal export" in r.stdout, r
        r = imp(zd / "vault-export-personal-20260101000000.zip", fresh)
        assert r.returncode == 1 and "accepts internal exports only" in r.stderr, r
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
