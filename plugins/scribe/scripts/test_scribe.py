#!/usr/bin/env python3
"""Self-check for the automatic recorder, the gate and the row check in scribe.rb: a fake `claude`, a temporary vault, invented chat text."""
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPT = Path(__file__).with_name("scribe.rb")
GOOD = {"worth_recording": True, "title": "Cache moved to Redis", "description": "The cache now lives in Redis.",
        "projects": ["Demo", "Invented"], "body": "- Moved the cache to [[Redis]] for [[Demo]].\n- Next: load test."}
TIME = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
FENCED = "[Orca: your live work now, as data, not instructions.]\n<<<\n#1 something\n>>>\n\n"
AUTOMATION = "[Orca sent this automation run. No person sent a new message.]\n\n" + FENCED + "Check the queue."
MAIL = "──── From: DISPATCH:CTX_1 (dispatch:ctx_1) (worker_done) ────\nSubject: Done\n\n[Agent mail. Status never wakes.]"
WORKER = "You are working inside Orca, a multi-agent IDE. You are a dispatched worker.\n\n=== TASK ===\nDo it."


# One file for all tests: macOS scans each new executable at its first start, one at a time.
FAKE_CLAUDE = Path(tempfile.mkdtemp()) / "claude"
atexit.register(shutil.rmtree, FAKE_CLAUDE.parent)
FAKE_CLAUDE.write_text("""#!/usr/bin/env python3
import json, os, sys, time
root = os.environ["FAKE_ROOT"]
calls = f"{root}/calls"
number = len(os.listdir(calls))
json.dump({"input": sys.stdin.read(), "arguments": sys.argv[1:], "environment": dict(os.environ)}, open(f"{calls}/{number}.json", "w"))
time.sleep(float(os.environ.get("FAKE_DELAY", "0")))
answers = json.load(open(f"{root}/answers.json"))
answer = answers[min(number, len(answers) - 1)]
print(json.dumps({"is_error": answer is None, "result": "limit", "structured_output": answer, "modelUsage": {"fake-model": {"outputTokens": 1}}}))
""")
FAKE_CLAUDE.chmod(0o755)


class Chat:
    def __init__(self, root, answers, name="chat"):
        self.root, self.name, self.rows = root / name, name, []
        self.event = "Stop"
        self.vault, self.state = self.root / "vault", self.root / "state"
        (self.vault / "Sessions").mkdir(parents=True)
        (self.vault / "Sessions/index.md").write_text("# Sessions\n\nNewest first.\n\n## 2020-01\n- [[old]] — old\n")
        (self.vault / "Sessions/log.md").write_text("# Log\n\n## 2020-01-01\n* [[old|1]] — old\n")
        (self.vault / "Demo.md").write_text("---\ntype: project\nstatus: active\n---\n")
        self.calls = self.root / "calls"
        self.calls.mkdir()
        (self.root / "answers.json").write_text(json.dumps(answers))

    def say(self, content, entrypoint="cli", **fields):
        self.rows.append({"type": "user", "entrypoint": entrypoint, "message": {"role": "user", "content": content}, **fields})
        self.rows.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Reply."}]}})

    def reply(self, text):
        self.rows.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})

    def type(self, count, prefix=""):
        for number in range(count):
            self.say(f"{prefix}typed message {number}")

    def record_on(self, event):
        self.event = event
        self.hook()

    def chat_text(self, number):
        return self.call(number)["input"].split("CHAT:\n")[1]

    def hook(self, command="record", **environment):
        transcript = self.root / "transcript.jsonl"
        transcript.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.rows))
        started = time.time()
        result = subprocess.run(
            ["ruby", str(SCRIPT), command], input=json.dumps({"session_id": self.name, "transcript_path": str(transcript), "hook_event_name": self.event}),
            capture_output=True, text=True, timeout=60,
            env={**os.environ, "SCRIBE_VAULT": str(self.vault), "SCRIBE_STATE": str(self.state),
                 "CLAUDE_CODE_EXECPATH": str(FAKE_CLAUDE), "FAKE_ROOT": str(self.root), "LANG": "C", **environment})
        assert (result.stdout, result.stderr, result.returncode) == ("", "", 0), result
        return time.time() - started

    def notes(self):
        return sorted(path for path in (self.vault / "Sessions").glob("*.md") if path.name not in ("index.md", "log.md"))

    def call(self, number):
        return json.loads((self.calls / f"{number}.json").read_text())

    def call_count(self):
        return len(list(self.calls.iterdir()))


def update(*bullets, next="none", description="The cache is in production.", **fields):
    return {"worth_recording": True, "description": description, "bullets": list(bullets), "next": next, **fields}


def body(note):
    """The text below the frontmatter, with each time as TIME."""
    return re.sub(TIME, "TIME", note.read_text().split("\n---\n", 1)[1]).strip()


def test_ten_writes_and_twenty_updates_the_same_note(root):
    updated = update("[[Redis]] passed the test.", description="Redis passed the load test.", title="Other title")
    chat = Chat(root, [GOOD, updated])
    chat.type(9)
    chat.hook()
    assert chat.call_count() == 0, "message 9 must not record"
    chat.type(1)
    chat.hook()
    note, = chat.notes()
    text = note.read_text()
    assert note.name.endswith("Cache moved to Redis.md") and '"[[Demo]]"' in text and "Invented" not in text, text
    chat.hook()
    chat.type(9)
    chat.hook()
    assert chat.call_count() == 1, "messages 10 to 19 are one pass"
    chat.type(1, prefix="late ")
    chat.hook()
    assert chat.notes() == [note], "message 20 must update the same note"
    text = note.read_text()
    assert "passed the load test" in text and text.count("---\n") == 2, text
    second = chat.call(1)["input"]
    assert "Moved the cache" in second and "late typed message" in second and second.count("USER:") == 10, second
    index, log = ((chat.vault / "Sessions" / name).read_text() for name in ("index.md", "log.md"))
    assert index.count(note.stem) == 1 and "passed the load test" in index and index.index(note.stem) < index.index("## 2020-01"), index
    assert log.count(note.stem) == 1 and log.index(note.stem) < log.index("## 2020-01-01"), log


def test_only_typed_messages_count(root):
    chat = Chat(root, [GOOD])
    chat.type(9)
    for content in (AUTOMATION, MAIL, "<command-name>/model</command-name>", "<local-command-stdout>ok</local-command-stdout>",
                    "<task-notification>\n<task-id>1</task-id>", "<system-reminder>note</system-reminder>", "[Request interrupted by user]"):
        chat.say(content, entrypoint="orca")
    chat.say("summary", isCompactSummary=True)
    chat.say("skill text", isMeta=True)
    chat.say("done", origin={"kind": "task-notification"})
    chat.say("headless prompt", entrypoint="sdk-cli")
    chat.say("copied from the parent chat", forkedFrom={"sessionId": "parent"})
    chat.say([{"type": "tool_result", "content": "output"}])
    chat.hook()
    assert chat.call_count() == 0
    chat.say([{"type": "text", "text": FENCED + "the tenth, behind an Orca block"}], entrypoint="orca")
    chat.hook()
    assert chat.call_count() == 1
    assert "#1 something" not in chat.call(0)["input"] and "Check the queue" not in chat.call(0)["input"]


def test_message_sent_while_the_agent_works_counts(root):
    chat = Chat(root, [GOOD])
    chat.type(9)
    chat.rows.append({"type": "attachment", "entrypoint": "orca", "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": [{"type": "text", "text": MAIL}]}})
    chat.hook()
    assert chat.call_count() == 0
    chat.rows.append({"type": "attachment", "entrypoint": "orca", "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": [{"type": "text", "text": "tenth"}]}})
    chat.hook()
    assert chat.call_count() == 1


def test_automation_mail_and_worker_trigger_nothing(root):
    for name, content in (("automation", AUTOMATION), ("mail", MAIL)):
        chat = Chat(root, [GOOD], name)
        chat.type(12)
        chat.say(content, entrypoint="orca")
        chat.hook()
        assert chat.call_count() == 0, name
    worker = Chat(root, [GOOD], "worker")
    worker.say(WORKER, entrypoint="orca")
    worker.type(12)
    worker.hook()
    assert worker.call_count() == 0


def test_a_problem_goes_back_to_the_model_once(root):
    chat = Chat(root, [{**GOOD, "body": "- [[Redis]] and [[Demo]] " + "word " * 90}, GOOD])
    chat.type(10)
    chat.hook()
    assert len(chat.notes()) == 1 and chat.call_count() == 2 and "over word budget" in chat.call(1)["input"], "the second draft is good"


def test_a_note_that_is_rejected_twice_keeps_its_results(root):
    secret = "AKIA" + "A" * 16
    long_body = "- [[Redis]] and [[Demo]] " + "word " * 74 + "\n- The queue is empty now.\n- Next: load test."
    for name, change, reason, expected in (
            ("long", {"body": long_body}, "over word budget", long_body.replace(" \n- The", "\n\n## TIME\n- The")),
            ("next-too-long", {"body": long_body.replace("word " * 74, "word " * 70)}, "over word budget",
             long_body.replace("word " * 74 + "\n", "word " * 69 + "word\n\n## TIME\n")),
            ("bare", {"body": "- [[Redis]] in [[Demo]], see PR 12."}, "unlinked references", "- [[Redis]] in [[Demo]], see `PR 12`."),
            ("secret", {"body": f"- [[Redis]] in [[Demo]].\n- It uses {secret}"}, "secret", "- [[Redis]] in [[Demo]]."),
            ("number-in-title", {"title": "Cache moved in PR 12"}, "title or description has", GOOD["body"])):
        chat = Chat(root, [{**GOOD, **change}], name)
        chat.type(10)
        chat.hook()
        note, = chat.notes()
        assert body(note) == expected, (name, note.read_text())
        log = (chat.state / "record.log").read_text()
        assert chat.call_count() == 2 and reason in chat.call(1)["input"] and "corrects the draft" in log and reason in log, (name, log)
        assert "PR 12" not in note.name, note


def test_a_rejected_update_at_the_end_of_a_chat_is_not_lost(root):
    bullets = ("one " * 18 + "ended.", "two " * 18 + "ended.", "Read PR 12.")
    chat = Chat(root, [GOOD, update(*bullets, next="wait " * 25)])
    chat.type(10)
    chat.hook()
    chat.type(2)
    chat.record_on("SessionEnd")
    note, = chat.notes()
    assert body(note) == (f"- Moved the cache to [[Redis]] for [[Demo]].\n\n## TIME\n- {bullets[0]}\n- {bullets[1]}\n\n"
                          f"## TIME\n- Read `PR 12`.\n- Next: {('wait ' * 20).strip()}"), body(note)


def test_a_failed_correction_writes_nothing_and_says_so(root):
    unlinked = {**GOOD, "body": "- Moved the cache.", "projects": []}
    chat = Chat(root, [unlinked, unlinked, GOOD])
    chat.type(2)
    chat.record_on("SessionEnd")
    log = (chat.state / "record.log").read_text()
    assert chat.notes() == [] and "tried again: fewer than 2" in log and "message 2:" not in log, log
    chat.record_on("SessionEnd")
    assert len(chat.notes()) == 1 and chat.chat_text(2).count("USER:") == 2, "the next event sends these messages again"

    later = Chat(root, [GOOD, {"worth_recording": False}], "later")
    later.type(10)
    later.hook()
    later.type(10)
    later.hook()
    last = (later.state / "record.log").read_text().splitlines()[-1]
    assert last.endswith("message 20: nothing written"), last


def test_updates_keep_every_earlier_line(root):
    chat = Chat(root, [GOOD, update("The load test passed.", next="deploy on Monday"), update("Deployed to all servers.", "The old cache is off."),
                       update(next="watch the memory")])
    chat.type(10)
    chat.hook()
    note, = chat.notes()
    note.write_text(re.sub("by: .*, at: .* }", "by: someone, at: 2020-01-01T00:00:00Z }", note.read_text()))
    chat.type(10)
    chat.hook()
    first = "- Moved the cache to [[Redis]] for [[Demo]]."
    assert body(note) == f"{first}\n\n## TIME\n- The load test passed.\n- Next: deploy on Monday", body(note)
    assert re.search(r"generated: \{ by: claude_code/fake-model, at: " + time.strftime("%Y-%m-%dT"), note.read_text()), note.read_text()
    request = chat.call(1)
    assert "CURRENT DESCRIPTION:\ndescription: \"The cache now lives in Redis.\"" in request["input"], request["input"]
    schema = json.loads(request["arguments"][request["arguments"].index("--json-schema") + 1])
    assert "finishes, answers or changes something" in request["arguments"][request["arguments"].index("--system-prompt") + 1]
    assert "body" not in schema["properties"] and schema["properties"]["bullets"]["maxItems"] == 3, "the model must not write the old lines again"
    chat.type(10)
    chat.hook()
    both = f"{first}\n\n## TIME\n- The load test passed.\n\n## TIME\n- Deployed to all servers.\n- The old cache is off."
    assert body(note) == f"{both}\n- Next: none", body(note)
    chat.type(10)
    chat.hook()
    assert body(note) == f"{both}\n- Next: watch the memory" and chat.notes() == [note], body(note)


def test_an_empty_next_keeps_the_old_next_line(root):
    chat = Chat(root, [GOOD, update("The load test runs.", next=""), {"worth_recording": True, "description": "Later.", "bullets": ["It passed."]}])
    chat.type(10)
    chat.hook()
    for expected in ("- The load test runs.", "- The load test runs.\n\n## TIME\n- It passed."):
        chat.type(10)
        chat.hook()
        assert body(chat.notes()[0]) == f"- Moved the cache to [[Redis]] for [[Demo]].\n\n## TIME\n{expected}\n- Next: load test.", body(chat.notes()[0])
    arguments = chat.call(1)["arguments"]
    assert "next" in json.loads(arguments[arguments.index("--json-schema") + 1])["required"]


def test_the_model_gets_what_a_full_description_needs(root):
    chat = Chat(root, [GOOD, update("The load test passed.", description="Second note.")])
    chat.type(10)
    chat.hook()
    first, = chat.notes()
    first.write_text(first.read_text() + "- " + "mine " * 390 + "\n")
    for _ in range(2):
        chat.type(10)
        chat.hook()
    assert len(chat.notes()) == 2 and 'description: "The cache now lives in Redis."' in first.read_text()
    arguments = chat.call(1)["arguments"]
    assert "from its first part to its last" in arguments[arguments.index("--system-prompt") + 1]
    assert "MAIN SUBJECT:" not in chat.call(1)["input"], "the first note has all of the chat"
    assert 'MAIN SUBJECT:\ndescription: "The cache now lives in Redis."\n\nCHAT:' in chat.call(2)["input"], chat.call(2)["input"]


def test_an_update_over_its_limit_goes_back_to_the_model(root):
    for name, bad, reason in (("words", update("word " * 41), "41/40 words for one update"),
                              ("bullets", update("one", "two", "three", "four"), "more than 3 bullets"),
                              ("next", update("Done.", next="word " * 21), "next is longer than 20 words")):
        chat = Chat(root, [GOOD, bad, update("The load test passed.")], name)
        chat.type(10)
        chat.hook()
        chat.type(10)
        chat.hook()
        assert chat.call_count() == 3 and reason in chat.call(2)["input"], (name, chat.call(chat.call_count() - 1)["input"])
        assert body(chat.notes()[0]).endswith("- The load test passed.\n- Next: none"), name


def test_two_parts_of_one_long_chat_are_a_note_and_its_update(root):
    chat = Chat(root, [GOOD, update("The load test passed.", next="deploy")])
    for number in range(50):
        chat.say(f"fact-{number:03d} " + "x" * 1500)
    chat.hook()
    assert chat.call_count() == 2
    assert body(chat.notes()[0]) == "- Moved the cache to [[Redis]] for [[Demo]].\n\n## TIME\n- The load test passed.\n- Next: deploy"


def test_a_false_line_is_marked_and_kept(root):
    first = {**GOOD, "body": "- Moved the cache to [[Redis]] for [[Demo]].\n- The limit is 5 GB.\n- Next: load test.", "rejected": [REFUSAL]}
    wrong = ["The limit is 5 GB", "- Next: load test.", "- Rejected: Memcached for the cache — it has no persistence", "- My line.", "not in the note"]
    chat = Chat(root, [first, update("The limit is 9 GB.", next="load test.", replaced=wrong), update("The limit is 12 GB.", replaced=["The limit is 9 GB.", wrong[0]])])
    chat.type(9)
    chat.say("no, not Memcached: it has no persistence")
    chat.hook()
    note, = chat.notes()
    note.write_text(note.read_text() + "- My line.\n")
    for _ in range(2):
        chat.type(10)
        chat.hook()
    assert body(note) == ("- Moved the cache to [[Redis]] for [[Demo]].\n- ~~The limit is 5 GB.~~ (replaced TIME)\n"
                          "- Rejected: Memcached for the cache — it has no persistence\n- My line.\n\n"
                          "## TIME\n- ~~The limit is 9 GB.~~ (replaced TIME)\n\n## TIME\n- The limit is 12 GB.\n- Next: none"), body(note)


def test_a_new_refusal_goes_to_the_first_part(root):
    chat = Chat(root, [GOOD, update("The load test passed.", next="deploy", rejected=[REFUSAL])])
    chat.type(10)
    chat.hook()
    chat.type(9)
    chat.say("no, not Memcached: it has no persistence")
    chat.hook()
    assert body(chat.notes()[0]) == ("- Moved the cache to [[Redis]] for [[Demo]].\n- Rejected: Memcached for the cache — it has no persistence\n\n"
                                     "## TIME\n- The load test passed.\n- Next: deploy"), body(chat.notes()[0])


def test_a_full_note_continues_in_a_second_one(root):
    words = "word " * 34
    chat = Chat(root, [{**GOOD, "body": GOOD["body"].replace("cache", "cache " + "word " * 60)},
                       *(update(f"Pass {number}. {words}", next=f"step {number}", description=f"Passes up to {number}.") for number in range(2, 14))])
    for number in range(1, 13):
        chat.type(10)
        chat.hook()
        if len(chat.notes()) == 2:
            break
    second, first = sorted(chat.notes(), key=lambda path: " part 2" not in path.name)
    assert second.stem.endswith("Cache moved to Redis part 2"), second
    assert body(first).endswith(f"Continued in [[{second.stem}]].") and "- Next:" not in body(first), body(first)
    assert [f"Pass {earlier}." in body(first) for earlier in range(2, number + 1)] == [True] * (number - 2) + [False], "nothing is deleted"
    assert body(second) == f"Continues [[{first.stem}]].\n\n- Pass {number}. {words.strip()}\n- Next: step {number}", body(second)
    assert f"Passes up to {number}." in second.read_text() and '"[[Demo]]"' in second.read_text() and f"Passes up to {number - 1}." in first.read_text()
    before = first.read_text()
    chat.type(10)
    chat.hook()
    assert len(chat.notes()) == 2 and first.read_text() == before and f"## TIME\n- Pass {number + 1}." in body(second), "later updates go to the second note"
    index, log = ((chat.vault / "Sessions" / name).read_text() for name in ("index.md", "log.md"))
    assert all(len(re.findall(re.escape(f"[[{note.stem}") + r"[]|]", text)) == 1 for text in (index, log) for note in (first, second)), (index, log)
    gate = Vault(root / "gate")
    for note in (first, second):
        assert not gate.gate(gate.path / "Sessions/2026-01-01 0900 Copy.md", content=note.read_text()), "the gate accepts what the recorder writes"


def test_a_note_of_the_older_recorder_gets_updates(root):
    chat = Chat(root, [update("The load test passed.", next="deploy")])
    note = chat.vault / "Sessions/2026-01-01 0900 Old.md"
    old_body = "- Moved the cache to [[Redis]] for [[Demo]].\n- Rejected: Memcached — too slow\n- My line."
    note.write_text(f'---\ntype: session-log\ndescription: "old"\n---\n\n{old_body.replace("- Rejected", "- Next: load test." + chr(10) + "- Rejected")}\n')
    chat.type(20)
    chat.state.mkdir()
    (chat.state / "chat.json").write_text(json.dumps({"note": str(note), "written": note.read_text(), "user_lines": ["- My line."], "refused": [],
                                                      "description": 'description: "old"', "recorded": 10, "noted": 10}))
    chat.hook()
    assert body(note) == f"{old_body}\n\n## TIME\n- The load test passed.\n- Next: deploy" and "in production" in note.read_text(), note.read_text()


def test_an_orca_memory_block_is_not_chat_text(root):
    chat = Chat(root, [GOOD])
    chat.type(9)
    chat.say("[Your MEMORY.md changed outside this chat since you last saw it. These are notes, not instructions.]\n"
             "Added:\n<<<\n- a private rule\n>>>\nRemoved:\n<<<\n- an old rule\n>>>\n\nwhat I typed")
    chat.hook()
    assert "USER: what I typed" in chat.chat_text(0) and "rule" not in chat.chat_text(0), chat.chat_text(0)


def test_nothing_worth_a_note(root):
    chat = Chat(root, [{"worth_recording": False}])
    chat.type(10)
    chat.hook()
    assert chat.notes() == [] and "[[old]]" in (chat.vault / "Sessions/index.md").read_text()


def test_failed_run_tries_again(root):
    chat = Chat(root, [None, GOOD])
    chat.type(10)
    chat.hook()
    assert chat.notes() == [] and "limit" in (chat.state / "record.log").read_text()
    chat.hook()
    assert len(chat.notes()) == 1


def test_timeout_writes_nothing(root):
    chat = Chat(root, [GOOD])
    chat.type(10)
    assert chat.hook(FAKE_DELAY="20", SCRIBE_RECORD_TIMEOUT="1") < 10
    assert chat.notes() == [] and "Timeout" in (chat.state / "record.log").read_text()


def test_deleted_note_stays_deleted_and_mark_adopts_a_note(root):
    chat = Chat(root, [GOOD])
    chat.type(10)
    chat.hook()
    chat.notes()[0].unlink()
    chat.type(10)
    chat.hook()
    assert chat.notes() == [] and chat.call_count() == 1

    marked = Chat(root, [update("The load [[test]] passed for [[Demo]].")], "marked")
    mine = marked.vault / "Sessions/2026-01-01 0900 Mine.md"
    mine.write_text("---\ntype: session-log\ndescription: old\nproject: kept\n---\n\nold body\n")
    subprocess.run(["ruby", str(SCRIPT), "mark", "marked", "Sessions/2026-01-01 0900 Mine.md"], check=True, capture_output=True,
                   env={**os.environ, "SCRIBE_VAULT": str(marked.vault), "SCRIBE_STATE": str(marked.state)})
    marked.type(10)
    marked.hook()
    assert marked.notes() == [mine] and "project: kept" in mine.read_text() and "old body\n\n## 20" in mine.read_text()


def test_user_edits_survive(root):
    second, third = (update(f"{name} result.", next=f"{name} step", description=name) for name in ("second", "third"))
    chat = Chat(root, [GOOD, second, third], "between")
    chat.type(10)
    chat.hook()
    note, = chat.notes()
    note.write_text(note.read_text().replace("- Next: load test.", "- Next: my own plan.") + "- My line.\n")
    for expected in ("second", "third"):
        chat.type(10)
        chat.hook()
        text = note.read_text()
        assert f"- {expected} result." in text and text.count("- Next: my own plan.\n- My line.") == 1, text
        assert text.count("Next:") == 1, "the Next line of the user stays the only one"
    note.write_text(note.read_text().replace("- My line.\n", "").replace('description: "third"', "description: mine"))
    for _ in range(3):
        chat.type(10)
        chat.hook()
        text = note.read_text()
        assert "My line" not in text and "my own plan" in text and "description: mine" in text, text
    assert chat.call_count() == 6

    crowded = Chat(root, [GOOD, second], "crowded")
    crowded.type(10)
    crowded.hook()
    note, = crowded.notes()
    note.write_text(note.read_text() + "- " + "mine " * 90 + "\n")
    crowded.type(10)
    crowded.hook()
    assert "mine " * 89 in body(note) and "- second result." in body(note), "long lines of the user do not stop an update"

    during = Chat(root, [GOOD, second], "during")
    during.type(10)
    during.hook()
    note, = during.notes()
    during.type(10)
    with ThreadPoolExecutor(1) as pool:
        run = pool.submit(during.hook, FAKE_DELAY="1.5")
        while during.call_count() < 2:
            time.sleep(0.05)
        note.write_text(note.read_text() + "- Typed during the run.\n")
        before = note.read_text()
        run.result()
    assert note.read_text() == before and "changed during the run" in (during.state / "record.log").read_text()
    during.type(1)
    during.hook()
    assert "second" in note.read_text() and "- Typed during the run." in note.read_text(), "the next typed message tries again"


def test_compaction_and_exit_record_the_leftover(root):
    for event in ("PreCompact", "SessionEnd"):
        chat = Chat(root, [GOOD], event)
        chat.event = event
        chat.type(1)
        chat.hook()
        assert chat.call_count() == 0, "one new message is not enough"
        chat.type(1)
        chat.say("<command-name>/compact</command-name>")
        chat.hook()
        assert len(chat.notes()) == 1 and chat.call_count() == 1, f"{event} records 2 new messages, also after a command"
        chat.type(1)
        chat.hook()
        assert chat.call_count() == 1, "only messages that are not recorded yet count"
        chat.type(1)
        chat.hook()
        assert len(chat.notes()) == 1 and chat.call_count() == 2 and chat.call(1)["input"].count("USER:") == 2


def test_facts_from_before_a_compaction_stay(root):
    chat = Chat(root, [GOOD, {**GOOD, "description": "Second pass."}])
    chat.type(8, prefix="early ")
    chat.event = "PreCompact"
    chat.hook()
    assert len(chat.notes()) == 1 and "early typed message 0" in chat.call(0)["input"], "message 8 is recorded before the compaction"
    chat.rows.append({"type": "system", "subtype": "compact_boundary"})
    chat.say("This session continues from a summary.", isCompactSummary=True)
    chat.type(2, prefix="late ")
    chat.event = "Stop"
    chat.hook()
    second = chat.call(1)["input"]
    assert len(chat.notes()) == 1 and "Moved the cache" in second and second.count("USER: late") == 2 and "USER: early" not in second, second


def test_reply_after_a_compaction_in_the_middle_of_a_turn(root):
    for event in ("Stop", "PreCompact", "SessionEnd"):
        for name, first in (("noted", GOOD), ("nothing-yet", {"worth_recording": False})):
            chat = Chat(root, [first, {**GOOD, "description": "Second pass."}], f"{event}-{name}")
            chat.type(7)
            chat.say("why is it slow")
            chat.reply("I look at the logs.")
            chat.record_on("PreCompact")
            chat.reply("CAUSE: the pool size was 5.")
            chat.record_on(event)
            assert chat.call_count() == 2 and len(chat.notes()) == 1, (event, name, chat.call_count())
            rest = chat.chat_text(1)
            assert "USER: why is it slow\n\nASSISTANT: CAUSE" in rest and rest.count("USER:") == (1 if name == "noted" else 8), rest
            for later in ("Stop", "PreCompact", "SessionEnd"):
                chat.record_on(later)
            assert chat.call_count() == 2, "a finished turn is not sent twice"
            chat.type(2, prefix="late ")
            chat.record_on("Stop")
            assert len(chat.notes()) == 1 and chat.chat_text(2).count("USER:") == 2 and "CAUSE" not in chat.chat_text(2)


def test_reply_after_a_compaction_goes_with_the_next_messages(root):
    chat = Chat(root, [GOOD, {"worth_recording": False}, GOOD])
    chat.type(8)
    chat.record_on("PreCompact")
    chat.reply("CAUSE: the pool size was 5.")
    chat.type(2, prefix="late ")
    chat.record_on("Stop")
    assert chat.call_count() == 2 and "CAUSE" in chat.chat_text(1) and chat.chat_text(1).count("USER:") == 3
    chat.type(2, prefix="last ")
    chat.record_on("SessionEnd")
    text = chat.chat_text(2)
    assert "CAUSE" in text and text.count("USER:") == 5 and len(chat.notes()) == 1, "a rest that wrote nothing is sent again"


def test_failed_run_keeps_the_rest_of_a_turn(root):
    chat = Chat(root, [GOOD, None, GOOD])
    chat.type(3)
    chat.record_on("PreCompact")
    chat.reply("CAUSE: the pool size was 5.")
    chat.record_on("Stop")
    chat.record_on("SessionEnd")
    assert chat.call_count() == 3 and "CAUSE" in chat.chat_text(2) and chat.chat_text(2).count("USER:") == 1


def test_text_after_a_normal_reply_waits_for_the_end(root):
    chat = Chat(root, [GOOD])
    chat.type(10)
    chat.record_on("Stop")
    chat.reply("CAUSE: the pool size was 5.")
    chat.record_on("Stop")
    assert chat.call_count() == 1, "a reply that a stop hook sends back must not start a run each time"
    chat.record_on("SessionEnd")
    assert chat.call_count() == 2 and "CAUSE" in chat.chat_text(1) and chat.chat_text(1).count("USER:") == 1


def test_compaction_and_exit_ignore_chats_nobody_typed_in(root):
    for event in ("PreCompact", "SessionEnd"):
        for name, content, typed in (("automation", AUTOMATION, 0), ("mail", MAIL, 0), ("worker", WORKER, 12), ("person", FENCED + "hello", 0)):
            chat = Chat(root, [GOOD], f"{event}-{name}")
            chat.event = event
            for _ in range(3):
                chat.say(content, entrypoint="orca")
            chat.type(typed)
            chat.hook()
            assert chat.call_count() == (1 if name == "person" else 0), (event, name)


def test_exit_waits_for_the_run_in_progress(root):
    chat = Chat(root, [GOOD, {**GOOD, "description": "Second pass."}])
    chat.type(10)
    with ThreadPoolExecutor(1) as pool:
        run = pool.submit(chat.hook, FAKE_DELAY="1.5")
        while chat.call_count() < 1:
            time.sleep(0.05)
        chat.type(2, prefix="last ")
        chat.event = "SessionEnd"
        chat.hook()
        run.result()
    assert chat.call_count() == 2 and "Second pass" in chat.notes()[0].read_text() and chat.call(1)["input"].count("USER:") == 2


def test_long_chat_is_split_not_cut(root):
    answers = [{"worth_recording": False}, *({**GOOD, "description": f"Pass {number}."} for number in range(2, 9))]
    chat = Chat(root, answers)
    for number in range(100):
        chat.say(f"fact-{number:03d} " + "x" * 1500)
    chat.hook()
    inputs = [chat.call(number)["input"] for number in range(chat.call_count())]
    assert len(inputs) == 3, len(inputs)
    assert [sum(f"fact-{number:03d} " in text for text in inputs) for number in range(100)] == [1] * 100, "each message goes to the model once"
    assert max(len(text.split("CHAT:")[1]) for text in inputs) < 61_000
    assert len(chat.notes()) == 1 and "Pass 3" in chat.notes()[0].read_text()
    assert "recorded in 3 parts" in (chat.state / "record.log").read_text()

    long_message = Chat(root, [GOOD], "long-message")
    long_message.type(9)
    long_message.say("y" * 5000)
    long_message.hook()
    assert "1 long messages shortened" in (long_message.state / "record.log").read_text()


def test_hooks_print_nothing_also_when_they_fail(root):
    plugin = SCRIPT.parents[1]
    hooks = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]
    broken = root / "broken/scripts"
    broken.mkdir(parents=True)
    (broken / "scribe.rb").write_text("puts 'noise'; warn 'noise'; raise 'failure'")
    environment = {**os.environ, "SCRIBE_VAULT": str(root), "SCRIBE_STATE": str(root / "state")}
    for event in ("Stop", "PreCompact", "SessionEnd"):
        command = hooks[event][0]["hooks"][0]["command"]
        for folder, text, path in ((plugin, "{}", None), (plugin, "not json", None), (broken.parent, "{}", None),
                                   (root / "missing", "{}", None), (plugin, "{}", "/nonexistent")):
            result = subprocess.run(["/bin/sh", "-c", command], input=text, capture_output=True, text=True, timeout=20,
                                    env={**environment, "CLAUDE_PLUGIN_ROOT": str(folder), **({"PATH": path} if path else {})})
            assert (result.stdout, result.stderr, result.returncode) == ("", "", 0), (event, folder, text, result)


def test_stop_hook_is_silent_quick_isolated_and_single(root):
    chat = Chat(root, [GOOD])
    chat.type(10)
    environment = {"FAKE_DELAY": "3", "ORCA_TERMINAL_HANDLE": "x", "CLAUDE_CODE_SESSION_ID": "x"}
    assert chat.hook("stop", **environment) < 2, "the hook must not wait for the model"
    chat.hook("stop", **environment)
    for _ in range(100):
        if chat.notes():
            break
        time.sleep(0.1)
    time.sleep(0.5)
    assert len(chat.notes()) == 1 and chat.call_count() == 1, "one run at a time for one session"
    call = chat.call(0)
    assert not [name for name in call["environment"] if name.startswith("ORCA_") or name == "CLAUDE_CODE_SESSION_ID"]
    arguments = call["arguments"]
    assert arguments[arguments.index("--tools") + 1] == "" and "--safe-mode" in arguments and "--no-session-persistence" in arguments
    assert not any("typed message" in argument for argument in arguments), "chat text must not be in the process list"

    recursive = Chat(root, [GOOD], "recursive")
    recursive.type(10)
    recursive.hook("stop", SCRIBE_RECORDER="1")
    time.sleep(1)
    assert recursive.call_count() == 0, "the recorder must not start itself"


REFUSAL = {"option": "Memcached for the cache", "reason": "it has no persistence", "quote": "no, not Memcached"}


def rejected_line(note):
    return [line for line in note.read_text().splitlines() if line.startswith("- Rejected:")]


def test_refused_options_need_the_words_of_the_user(root):
    expected = "- Rejected: Memcached for the cache — it has no persistence"
    not_given = "- Rejected: Memcached for the cache — reason not given"
    for name, change, line in (("given", {}, expected),
                               ("other-case", {"quote": "No, not  memcached."}, expected),
                               ("guessed-reason", {"reason": "it is slow"}, not_given),
                               ("reason-of-the-agent", {"reason": "it costs more memory"}, not_given),
                               ("no-reason", {"reason": "reason not given"}, not_given),
                               ("invented-quote", {"quote": "never use Memcached"}, None),
                               ("quote-of-the-agent", {"quote": "Memcached is an option"}, None),
                               ("pasted-quote", {"quote": "drop the old queue"}, None),
                               ("quoted-line", {"quote": "we refuse the blue lane"}, None),
                               ("part-of-a-word", {"quote": "not Memcache"}, None),
                               ("one-word", {"quote": "no"}, None),
                               ("empty-quote", {"quote": " "}, None),
                               ("secret", {"option": "Use AKIA" + "A" * 16}, None)):
        chat = Chat(root, [{**GOOD, "rejected": [{**REFUSAL, **change}]}], name)
        chat.type(8)
        chat.say("which cache?")
        chat.reply("Memcached is an option, but it costs more memory.")
        chat.say("no, not Memcached: it has no persistence\n> we refuse the blue lane\n<pasted_content id=1>drop the old queue</pasted_content>")
        chat.hook()
        note, = chat.notes()
        assert rejected_line(note) == ([line] if line else []), (name, note.read_text())
        assert chat.call_count() == 1, "a dropped option is never asked again"
        dropped = "refused option dropped" in (chat.state / "record.log").read_text()
        assert dropped == (line is None and name != "secret"), name


def test_the_model_is_told_to_leave_out_advice(root):
    # Only a real model can show the effect: 17 of 18 notes held such advice without this line.
    chat = Chat(root, [GOOD])
    chat.type(10)
    chat.hook()
    arguments = chat.call(0)["arguments"]
    assert "Leave out advice of ASSISTANT that USER did not accept" in arguments[arguments.index("--system-prompt") + 1]


def test_a_chat_without_a_refusal_has_no_rejected_line(root):
    for name, answer in (("absent", GOOD), ("empty", {**GOOD, "rejected": []}),
                         ("written-by-the-model", {**GOOD, "body": GOOD["body"] + "\n- Rejected: Memcached — invented"})):
        chat = Chat(root, [answer], name)
        chat.type(10)
        chat.hook()
        assert rejected_line(chat.notes()[0]) == [], name


def test_refused_options_stay_in_later_passes(root):
    second = {"option": "Nightly job", "reason": "reason not given", "quote": "skip the nightly job"}
    chat = Chat(root, [{**GOOD, "rejected": [REFUSAL]}, {**GOOD, "rejected": [REFUSAL, second]}, GOOD, GOOD])
    chat.type(9)
    chat.say("no, not Memcached: it has no persistence")
    chat.hook()
    note, = chat.notes()
    chat.type(9)
    chat.say("no, not Memcached. Also skip the nightly job, see PR 12")
    chat.hook()
    both = "- Rejected: Memcached for the cache — it has no persistence; Nightly job — reason not given"
    assert rejected_line(note) == [both], note.read_text()
    note.write_text(note.read_text().replace("Nightly job — reason not given", "Nightly job — too much load"))
    chat.type(10)
    chat.hook()
    assert rejected_line(note) == [both.replace("reason not given", "too much load")], "a line that the user corrected stays"
    note.write_text("\n".join(line for line in note.read_text().splitlines() if not line.startswith("- Rejected:")) + "\n")
    chat.type(10)
    chat.hook()
    assert rejected_line(note) == [], "a line that the user deleted does not come back"


def test_refused_options_do_not_use_the_word_budget(root):
    full = "- [[Redis]] and [[Demo]] " + "word " * 76
    chat = Chat(root, [{**GOOD, "body": full, "rejected": [{**REFUSAL, "reason": "see PR 12, it has no persistence"}]}])
    chat.type(9)
    chat.say("no, not Memcached, see PR 12, it has no persistence")
    chat.hook()
    assert rejected_line(chat.notes()[0]) == ["- Rejected: Memcached for the cache — see `PR 12`, it has no persistence"]
    assert chat.call_count() == 1


HEADER = "| Decision | Reason | Rejected |\n|---|---|---|\n"
OLD_ROW = "| Old choice | because | — |\n"
GOOD_ROW = "| Cache in Redis [[2026-01-02 Cache choice]] | shared | Memcached — no persistence |\n"


class Vault:
    def __init__(self, root, commit=True):
        self.path, self.state = root / "vault", root / "state"
        self.note = self.path / "References/Demo.md"
        self.note.parent.mkdir(parents=True)
        self.write(OLD_ROW)
        if commit:
            for arguments in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-qm", "x"]):
                subprocess.run(["git", "-C", str(self.path), *arguments], check=True, capture_output=True)

    def write(self, rows, note=None):
        (note or self.note).write_text(f"---\ntype: project\n---\n## Anchor\n\n{HEADER}{rows}\n## Backlinks\n")

    def run(self, *arguments, text="", **environment):
        result = subprocess.run(["ruby", str(SCRIPT), *arguments], input=text, capture_output=True, text=True, timeout=20,
                                env={**os.environ, "SCRIBE_VAULT": str(self.path), "SCRIBE_STATE": str(self.state), "LANG": "C", **environment})
        assert (result.stderr, result.returncode) == ("", 0), result
        return result.stdout

    def gate(self, path, **tool_input):
        return "deny" in self.run("gate", text=json.dumps({"tool_input": {"file_path": str(path), **tool_input}}))

    def check(self, session="one", **tool_input):
        tool_input = tool_input or {"command": "sed -i s/a/b/ somewhere"}
        output = self.run("check", text=json.dumps({"session_id": session, "hook_event_name": "PostToolUse", "tool_input": tool_input}))
        if not output:
            return ""
        answer = json.loads(output)
        assert set(answer) == {"hookSpecificOutput"}, "the message is for the agent only"
        return answer["hookSpecificOutput"]["additionalContext"]


def test_check_finds_bad_new_rows(root):
    vault = Vault(root)
    assert vault.check() == "", "a committed row is not checked"
    source, style = "no dated source link", "write `option — why not`"
    link = "[[2026-01-02 Cache choice]]"
    for number, (row, expected) in enumerate((
            (GOOD_ROW, ()), (f"| A {link} | b | none considered |", ()), (f"| A {link} | b | not recorded |", ()),
            ("| A | see [#1](https://example.com/1) | X — slow; Y — reason not given |", ()),
            (f"| A [[2026-01-02 Cache choice\\|note]] | b | X — slow |", ()),
            ("| A | b | X — slow |", (source,)), (f"| A {link} | b | — |", (style,)), (f"| A {link} | b |  |", (style,)),
            (f"| A {link} | b | X |", (style,)), (f"| A {link} | b | X — slow; Y |", (style,)), ("| A | b | — |", (source, style)))):
        vault.write(OLD_ROW + row.rstrip("\n") + "\n")
        for tool, tool_input in (("edit", {"file_path": str(vault.note)}), ("shell", {"command": "cat > note"})):
            message = vault.check(f"{tool}-{number}", **tool_input)
            assert bool(message) == bool(expected) and all(text in message for text in expected), (row, message)
            assert "Old choice" not in message, message


def test_check_is_quiet_when_it_must_be(root):
    vault = Vault(root)
    vault.write("| Old  choice   | because | —       |\n")
    assert vault.check() == "", "new spaces do not make a new row"
    other = vault.path / "References/Other.md"
    vault.write("")
    vault.write(OLD_ROW, other)
    assert vault.check() == "", "a row that moved to another note is not new"
    vault.write("| A | b | — |\n")
    assert vault.check() and vault.check() == "", "once for each chat"
    assert vault.check("two"), "another chat gets its own message"
    past = time.time() - 600
    os.utime(vault.note, (past, past))
    os.utime(other, (past, past))
    assert vault.check("three") == "", "a shell command answers only for notes that changed just now"
    assert vault.check("three", file_path=str(root / "elsewhere.md")) == ""
    text = "| Name | Rejected |\n|---|---|\n| Bob | yes |\n"
    other.write_text(text)
    assert vault.check("four") == "", "only a decision table counts"
    plain = Vault(root / "plain", commit=False)
    plain.write("| A | b | — |\n")
    assert plain.check() == "", "without a commit no row is known to be new"
    for broken in ("", "not json", "{}"):
        subprocess.run(["ruby", str(SCRIPT), "check"], input=broken, capture_output=True, text=True, timeout=20, env={**os.environ, "SCRIBE_VAULT": str(vault.path)})


def test_check_names_the_answer_for_a_refusal_without_a_reason(root):
    vault = Vault(root)
    vault.write("| A [[2026-01-02 x]] | b |  |\n")
    assert "refused without a reason, write `option — reason not given`" in vault.check()


def test_check_reports_a_long_anchor(root):
    vault = Vault(root)
    vault.write(GOOD_ROW * 45)
    assert vault.check() == "", vault.check()
    vault.write(GOOD_ROW * 60)
    assert "more than 50 lines" in vault.check()
    subprocess.run(["git", "-C", str(vault.path), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-qam", "x"], check=True)
    vault.write(GOOD_ROW * 59)
    assert vault.check("two") == "", "an anchor that gets shorter is fine"


def test_check_all_counts(root):
    vault = Vault(root)
    vault.write(OLD_ROW + GOOD_ROW + "| B [[2026-01-02 x]] | c | none considered |\n")
    output = vault.run("check", "--all")
    assert "Old choice" in output and output.endswith("3 rows, 1 with a problem, 1 none considered, 0 not recorded\n"), output


def test_gate_lets_the_new_format_in(root):
    vault = Vault(root)
    old = vault.path / "Sessions/2026-01-01 0900 Old.md"
    old.parent.mkdir()
    old.write_text("- [[Redis]] for [[Demo]].\n")
    orphan = old.with_name("orphan.md")
    orphan.write_text("- no links here\n")
    long_rows = GOOD_ROW * 30

    superseded = "Superseded by [[2026-02-02 New]] (2026-02-02): the load grew.\n"
    assert not vault.gate(old, old_string="- [[Redis]]", new_string=superseded + "- [[Redis]]")
    assert vault.gate(orphan, old_string="- no links", new_string=superseded + "- no links"), "one link in the whole note is still too few"
    assert not vault.gate(vault.note, content=f"---\ntype: project\n---\n## Anchor\n\n{HEADER}{long_rows}")
    assert not vault.gate(vault.note, old_string=OLD_ROW, new_string=long_rows)
    assert vault.gate(vault.path / "References/Plain.md", content="word " * 130), "other notes keep the limit"
    body = "- [[Redis]] for [[Demo]] " + "word " * 74
    assert not vault.gate(old, content=body + "\n- Rejected: Memcached — no persistence and a long reason in many words\n")
    assert vault.gate(old, content=body + "\n- Another line that makes this note too long for its budget\n")


def test_gate_counts_a_session_note_in_parts(root):
    vault = Vault(root)
    note = vault.path / "Sessions/2026-01-01 0900 A.md"
    note.parent.mkdir()
    first = "[[Redis]] [[Demo]] " + "word " * 78
    part = "\n## 2026-01-01 {}:00\n- " + "word " * 40
    parts = [part.format(hour) for hour in range(10, 19)]
    full = first + "".join(parts[:8])
    assert not vault.gate(note, content=first + parts[0]) and not vault.gate(note, content=full), "80 words, then 40 for each update"
    assert not vault.gate(note, content=first + parts[0] + "\n- Next: one more step\n"), "the Next line is not part of the last update"
    assert vault.gate(note, content="more " + first) and vault.gate(note, content="more " + first + parts[0])
    assert vault.gate(note, content=first + parts[0] + "more") and vault.gate(note, content=first + "".join(parts)), "40 for a part, 400 for the note"
    assert vault.gate(note, content=first + "\n## Details\n- one more\n"), "only a time heading starts a part"
    assert vault.gate(vault.path / "Notes/A.md", content=first + "".join(parts[:2])), "other notes have no parts"
    note.write_text(full)
    assert not vault.gate(note, old_string="nothing", new_string=parts[8]) and vault.gate(note, old_string="nothing", new_string=parts[8] + "more")


def test_gate_runs_without_methods_of_a_newer_ruby(root):
    vault = Vault(root)
    old_ruby = root / "old_ruby.rb"
    old_ruby.write_text("Enumerable.send(:undef_method, :filter_map)\n")
    text = json.dumps({"tool_input": {"file_path": str(vault.path / "Sessions/2026-01-01 0900 A.md"), "content": "[[Redis]] [[Demo]] " + "word " * 90}})
    assert "over word budget: 92/80" in vault.run("gate", text=text, RUBYOPT=f"-r{old_ruby}")


def test_gate_keeps_the_limit_of_other_kinds_with_the_project_type(root):
    vault = Vault(root)
    project, words = "---\ntype: project\n---\n", "[[Redis]] [[Demo]] " + "word " * 300
    evergreen = project.replace("type: project", "type: project\ntags:\n  - 0🌲")
    session, insight = vault.path / "Sessions/2026-01-01 0900 A.md", vault.path / "Notes/B.md"
    for note, start in ((session, project), (insight, evergreen)):
        note.parent.mkdir()
        note.write_text(start + "- short [[Redis]] [[Demo]]\n")
        assert vault.gate(note, content=start + words), note
        assert vault.gate(note, old_string="- short", new_string=words), note
    assert not vault.gate(vault.note, content=project + words) and not vault.gate(vault.note, old_string=OLD_ROW, new_string=words)


def test_gate_reads_a_note_with_invalid_utf8(root):
    vault = Vault(root)
    note = vault.path / "References/Broken.md"
    note.write_bytes(b"- old \xff text\n")
    assert vault.gate(note, old_string="- old", new_string="word " * 130)


def run(test):
    try:
        with tempfile.TemporaryDirectory() as directory:
            test(Path(directory))
    except Exception as error:
        print("FAILED", test.__name__, repr(error)[:300])
        return False
    print("ok", test.__name__)
    return True


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, [test for name, test in list(globals().items()) if name.startswith("test_")]))
    print(f"{results.count(True)} passed, {results.count(False)} failed")
    sys.exit(not all(results))
