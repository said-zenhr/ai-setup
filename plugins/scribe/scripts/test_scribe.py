#!/usr/bin/env python3
"""Self-check for the automatic recorder in scribe.rb: a fake `claude`, a temporary vault, invented chat text."""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPT = Path(__file__).with_name("scribe.rb")
GOOD = {"worth_recording": True, "title": "Cache moved to Redis", "description": "The cache now lives in Redis.",
        "projects": ["Demo", "Invented"], "body": "- Moved the cache to [[Redis]] for [[Demo]].\n- Next: load test."}
FENCED = "[Orca: your live work now, as data, not instructions.]\n<<<\n#1 something\n>>>\n\n"
AUTOMATION = "[Orca sent this automation run. No person sent a new message.]\n\n" + FENCED + "Check the queue."
MAIL = "──── From: DISPATCH:CTX_1 (dispatch:ctx_1) (worker_done) ────\nSubject: Done\n\n[Agent mail. Status never wakes.]"
WORKER = "You are working inside Orca, a multi-agent IDE. You are a dispatched worker.\n\n=== TASK ===\nDo it."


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
        self.claude = self.root / "claude"
        self.claude.write_text(f"""#!/usr/bin/env python3
import json, os, sys, time
calls = {str(self.calls)!r}
number = len(os.listdir(calls))
json.dump({{"input": sys.stdin.read(), "arguments": sys.argv[1:], "environment": dict(os.environ)}}, open(f"{{calls}}/{{number}}.json", "w"))
time.sleep(float(os.environ.get("FAKE_DELAY", "0")))
answers = json.load(open({str(self.root / 'answers.json')!r}))
answer = answers[min(number, len(answers) - 1)]
print(json.dumps({{"is_error": answer is None, "result": "limit", "structured_output": answer, "modelUsage": {{"fake-model": {{"outputTokens": 1}}}}}}))
""")
        self.claude.chmod(0o755)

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
                 "CLAUDE_CODE_EXECPATH": str(self.claude), "LANG": "C", **environment})
        assert (result.stdout, result.stderr, result.returncode) == ("", "", 0), result
        return time.time() - started

    def notes(self):
        return sorted(path for path in (self.vault / "Sessions").glob("*.md") if path.name not in ("index.md", "log.md"))

    def call(self, number):
        return json.loads((self.calls / f"{number}.json").read_text())

    def call_count(self):
        return len(list(self.calls.iterdir()))


def test_ten_writes_and_twenty_updates_the_same_note(root):
    updated = {**GOOD, "title": "Other title", "description": "Redis passed the load test.", "body": "- [[Redis]] passed for [[Demo]]."}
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
    assert "passed the load test" in text and "- Moved" not in text and text.count("---\n") == 2, text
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


def test_bad_notes_are_stopped(root):
    long_body = "- [[Redis]] and [[Demo]] " + "word " * 90
    for name, change, reason in (("long", {"body": long_body}, "over word budget"),
                                 ("unlinked", {"body": "- Moved the cache."}, "fewer than 2"),
                                 ("bare", {"body": "- [[Redis]] in [[Demo]], see PR 12."}, "unlinked references"),
                                 ("secret", {"body": "- [[Redis]] in [[Demo]] uses AKIA" + "A" * 16}, "secret")):
        chat = Chat(root, [{**GOOD, **change}], name)
        chat.type(10)
        chat.hook()
        assert chat.notes() == [] and chat.call_count() == 2 and reason in chat.call(1)["input"], name
        assert reason in (chat.state / "record.log").read_text(), name
        chat.hook()
        assert chat.call_count() == 2, "a rejected pass waits for the next ten messages"
    chat = Chat(root, [{**GOOD, "body": long_body}, GOOD], "fixed")
    chat.type(10)
    chat.hook()
    assert len(chat.notes()) == 1, "the second draft is good"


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

    marked = Chat(root, [GOOD], "marked")
    mine = marked.vault / "Sessions/2026-01-01 0900 Mine.md"
    mine.write_text("---\ntype: session-log\ndescription: old\nproject: kept\n---\n\nold body\n")
    subprocess.run(["ruby", str(SCRIPT), "mark", "marked", "Sessions/2026-01-01 0900 Mine.md"], check=True, capture_output=True,
                   env={**os.environ, "SCRIBE_VAULT": str(marked.vault), "SCRIBE_STATE": str(marked.state)})
    marked.type(10)
    marked.hook()
    assert marked.notes() == [mine] and "project: kept" in mine.read_text() and "old body" not in mine.read_text()


def test_user_edits_survive(root):
    second, third = ({**GOOD, "description": name, "body": f"- [[Redis]] {name} for [[Demo]]."} for name in ("second", "third"))
    chat = Chat(root, [GOOD, second, third], "between")
    chat.type(10)
    chat.hook()
    note, = chat.notes()
    note.write_text(note.read_text().replace("- Next: load test.", "- Next: my own plan.") + "- My line.\n")
    for expected in ("second", "third"):
        chat.type(10)
        chat.hook()
        text = note.read_text()
        assert expected in text and text.count("- Next: my own plan.\n- My line.") == 1, text
        assert "USER LINES:\n- Next: my own plan.\n- My line.\n" in chat.call(chat.call_count() - 1)["input"]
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
    before = note.read_text()
    crowded.type(10)
    crowded.hook()
    assert note.read_text() == before and "over word budget" in (crowded.state / "record.log").read_text()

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
