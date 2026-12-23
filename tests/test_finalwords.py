import asyncio
import json
import types
from unittest import mock

import pytest

from hub import brains, db, finalwords, settings

REAL_WRITER = True


@pytest.fixture(autouse=True)
def database(tmp_path):
    db.init(tmp_path / "hub.db")


class Process:
    """A claude CLI that answers each message with the events `answer` gives for it."""

    def __init__(self, answer):
        self.answer, self.out, self.heard = answer, asyncio.Queue(), []
        self.returncode, self.stdin, self.stdout = None, self, self

    def write(self, data):
        message = json.loads(data)
        self.heard.append(message["message"]["content"])
        if message.get("uuid"):
            self.emit({"type": "user", "uuid": message["uuid"]})
        for event in self.answer(message["message"]["content"]):
            self.emit(event)

    def emit(self, event):
        self.out.put_nowait(json.dumps(event).encode() + b"\n")

    async def drain(self):
        return None

    async def readline(self):
        return await self.out.get()

    async def wait(self):
        return self.returncode

    def kill(self):
        self.returncode = -9
        self.out.put_nowait(b"")


def words(*pieces):
    return [{"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}}} for piece in pieces]


def ended(text, **more):
    return [{"type": "stream_event", "event": {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}},
            {"type": "result", "subtype": "success", "result": text, **more}]


def message(text):
    return [*words(text), {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}, *ended(text)]


class Shown:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


def run(drafts, written, lines=("What is next?",), model="claude-opus-5-6", during=None, **more):
    """The turns for lines, whose model ends on drafts, with `written` as the events of the writer."""
    async def go():
        drafts_left, writers, said, shown = list(drafts), [], [], Shown()
        session = brains.ClaudeSession("main")
        session.proc = Process(lambda _: drafts_left.pop(0))
        session.warm = mock.AsyncMock(return_value=False)

        async def spawn(self):
            writers.append(Process(lambda _: written))
            return writers[-1]

        async def say(line):
            said.append(str(line))

        with mock.patch.object(finalwords.Writer, "_spawn", spawn):
            turns = []
            for line in lines:
                task = asyncio.create_task(session.turn(line, model, "medium", None, say, shown, **more))
                if during is not None:
                    await during(session)
                turns.append(await asyncio.wait_for(task, 5))
            await asyncio.sleep(0)
        return types.SimpleNamespace(turns=turns, session=session, writers=writers, said=said, shown=shown.calls)
    return asyncio.run(go())


WRITTEN = [*words("The call is at nine. ", "Then lunch."), *ended("The call is at nine. Then lunch.")]


def test_he_gets_the_written_message_and_never_the_draft():
    out = run([message("Draft: call 09:00, lunch after.")], WRITTEN)
    turn = out.turns[0]
    assert str(turn.text) == "The call is at nine. Then lunch."
    assert out.said == ["The call is at nine.", "Then lunch."]
    assert [call for call in out.shown if call[0] == "add"] == [("add", "The call is at nine. "), ("add", "Then lunch.")]
    assert turn.writer == "claude-opus-5-5" and turn.model == "claude-opus-5-6"
    asked = out.writers[0].heard[0]
    assert "What is next?" in asked and "Draft: call 09:00, lunch after." in asked


def test_the_first_sentence_is_said_while_the_rest_is_written():
    async def during(session):
        while session.writing is None or not session.writing.first_at:
            await asyncio.sleep(0)
        for _ in range(20):
            await asyncio.sleep(0)
        assert not session.writing.text
        for event in ended("The call is at nine. Then lunch."):
            session.writing.proc.emit(event)

    out = run([message("Draft.")], words("The call is at nine. ", "Then lunch."), during=during)
    assert out.said == ["The call is at nine.", "Then lunch."]


@pytest.mark.parametrize("written", [
    [{"type": "result", "subtype": "error", "is_error": True, "result": "overloaded"}],
    [{"type": "result", "subtype": "success", "result": ""}],
])
def test_the_draft_goes_out_when_the_writer_fails(written):
    out = run([message("Lunch is at noon.")], written)
    assert str(out.turns[0].text) == "Lunch is at noon." and out.turns[0].writer == ""
    assert out.said == ["Lunch is at noon."]
    assert ("add", "Lunch is at noon.") in out.shown


def test_a_message_that_loses_a_link_or_code_is_not_used():
    assert finalwords.lost("See https://example.com/a.", "See the page.")
    assert finalwords.lost("Run\n```\nls\n```", "Run ls.")
    assert finalwords.lost("![desk](/tmp/shot.png) Here.", "Here.")
    assert not finalwords.lost("See https://example.com/a.", "It is at https://example.com/a, sir.")


def test_stop_ends_the_writing_and_says_nothing():
    async def during(session):
        while session.writing is None or not session.writing.begun or session.writing.proc is None:
            await asyncio.sleep(0)
        session.kill()

    out = run([message("Lunch is at noon.")], [], during=during)
    assert out.turns[0].error == "stopped" and out.said == [] and str(out.turns[0].text) == ""


def test_the_session_hears_what_he_got_instead_of_its_draft():
    out = run([message("Draft one."), message("Draft two.")], WRITTEN, lines=("One?", "Two?"))
    assert out.session.proc.heard[0] == "One?"
    assert out.session.proc.heard[1].startswith("[your last message as he got it")
    assert "The call is at nine. Then lunch." in out.session.proc.heard[1] and out.session.proc.heard[1].endswith("Two?")


def test_words_before_a_tool_call_stay_as_they_were():
    first = [*words("Looking."), {"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "tool_use"}}}]
    out = run([[*first, *message("Lunch is at noon.")]], WRITTEN)
    assert out.shown[:2] == [("add", "Looking."), ("aside",)]
    assert "Looking." not in out.writers[0].heard[0] and out.said == ["The call is at nine.", "Then lunch."]


def test_nobody_writes_what_goes_to_somebody_else_or_what_the_writer_wrote_already():
    for more in ({"writes": False}, {"model": "claude-opus-5-5"}):
        out = run([message("Lunch is at noon.")], WRITTEN, **more)
        assert str(out.turns[0].text) == "Lunch is at noon." and out.writers == []


def test_a_failed_turn_is_not_written():
    out = run([[{"type": "result", "subtype": "error", "is_error": True, "result": "usage limit reached"}]], WRITTEN)
    assert "usage limit reached" in out.turns[0].error and out.writers == []


def test_he_picks_the_writer_or_turns_it_off():
    assert finalwords.brain() == ("claude-opus-5-5", "medium")
    settings.set_setting(finalwords.KEY, "claude-fable-5-2|high")
    assert finalwords.brain() == ("claude-fable-5-2", "high")
    settings.set_setting(finalwords.KEY, "off")
    assert finalwords.brain() is None and not finalwords.writes_after("claude-opus-5-6")


def test_the_writer_has_no_tools():
    argv = finalwords.Writing().quick.argv("claude")
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert "--include-partial-messages" in argv and argv[argv.index("--system-prompt") + 1].endswith(finalwords.JOB)


def test_a_spoken_reply_that_loses_a_link_is_the_draft_and_is_said_once():
    draft = "It is merged, see https://example.com/1 for more."
    out = run([message(draft)], WRITTEN)
    assert str(out.turns[0].text) == draft and out.said == [draft]


def test_a_draft_in_another_language_is_not_said_before_it_was_checked():
    draft = "Der Termin ist um neun und dann ist das Essen für Sie auch noch da."
    german = "Natürlich. Der Termin ist um neun und dann ist das Essen für Sie da."
    with mock.patch.object(brains.replycheck, "rewrite", mock.AsyncMock(return_value="The appointment is at nine.")):
        out = run([message(draft)], [*words("Natürlich. ", german[11:]), *ended(german)])
    assert out.said == ["The appointment is at nine."] and str(out.turns[0].text) == "The appointment is at nine."


def test_a_later_message_of_the_same_turn_is_the_one_that_counts():
    first = message("Half of it.")[:-1]
    out = run([[*first, *message("All of it.")]], WRITTEN)
    assert len(out.writers) == 2 and "All of it." in out.writers[1].heard[0]
    assert str(out.turns[0].text) == "The call is at nine. Then lunch."


def test_a_writer_that_died_while_it_waited_is_started_again():
    async def go():
        dead, alive = Process(lambda _: []), Process(lambda _: WRITTEN)
        dead.returncode = 1
        with mock.patch.object(finalwords.Writer, "_spawn", mock.AsyncMock(side_effect=[dead, alive])):
            return await finalwords.whole(None, "", "Draft.")
    assert asyncio.run(go()) == "The call is at nine. Then lunch."
