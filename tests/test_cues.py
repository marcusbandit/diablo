"""Expression cues (hub/cues.py): read once out of a reply, kept beside it, sent to Fish alone."""

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, charter, cues, db, devices, fishaudio, intro, personas, pronunciation, sentences, server
from hub import settings, standby, tts, usage, voiced
from tests.test_fish_tts import FakeClient, FakeStream, fish_events, pcm
from tests.test_speech_stream import read_events

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class TestRead(unittest.TestCase):
    def check(self, raw, plain, *ids):
        line = cues.read(raw)
        self.assertEqual(str(line), plain)
        self.assertEqual(line.expressive, raw)
        self.assertEqual(cues.used(line), list(ids))

    def test_a_cue_goes_and_the_sentence_stays_whole(self):
        self.check("[satisfied] The lights are off.", "The lights are off.", "satisfied")
        self.check("The lights are off. [sighing] All nine.", "The lights are off. All nine.", "sighing")
        self.check("It worked, [break] at last.", "It worked, at last.", "break")
        self.check("It worked [sigh].", "It worked.", "sighing")
        self.check("[very excited] We have a build!", "We have a build!", "excited")
        self.check("[Satisfied] Done.", "Done.", "satisfied")

    def test_pairs_go_and_their_words_stay(self):
        self.check("That is <whisper>our secret</whisper>.", "That is our secret.", "scoped_whisper")
        self.check("<slow>One</slow> thing.", "One thing.", "scoped_slow")

    def test_japanese_lines_lose_only_the_cue(self):
        self.check("[happy] おはようございます。[break]元気ですか。", "おはようございます。元気ですか。", "happy", "break")

    def test_lists_and_paragraphs_keep_their_lines(self):
        self.check("[calm] Two things:\n- the lamp\n- [break] the door", "Two things:\n- the lamp\n- the door", "calm", "break")
        self.check("Done.\n\n[curious]\nShall I go on?", "Done.\n\nShall I go on?", "curious")

    def test_ordinary_brackets_stay(self):
        for raw in ("See [1] and [2].", "Use `[break]` to pause.", "```\n[sighing]\n<slow>\n```", "items[break] = 1",
                    "Read [happy](https://example.com) first.", "[amused] is no cue.", "A [note] here, <b>bold</b>.",
                    "List[int] and dict[str, int].", "- [ ] one\n- [x] two", "if a < slow and b > 2:"):
            self.check(raw, raw)

    def test_a_word_in_brackets_is_not_a_cue(self):
        for raw in ("Press [Pause] to stop.", "Press [pause] to stop.", "Press [Break] to stop.", "Status: [moved] and [confused].",
                    "The mood was [happy].", "Options: [calm], [happy].", "``[break]`` and ``x [break] y``", "`` ` [sighing] ``"):
            self.check(raw, raw)

    def test_a_cue_may_touch_the_word_before_it(self):
        self.check("It is done[break] next one.", "It is done next one.", "break")
        self.check("(finally)[sighing], sir.", "(finally), sir.", "sighing")
        self.check("Well, [sarcastic] lovely.", "Well, lovely.", "sarcastic")

    def test_nothing_and_none(self):
        self.check("", "")
        self.assertEqual(cues.read(None), "")

    def test_strip_and_join_keep_both_versions(self):
        line = cues.read("  [happy] Good.  ").strip()
        self.assertEqual((line, line.expressive), ("Good.", "[happy] Good."))
        both = cues.join([line, "And more."])
        self.assertEqual((both, both.expressive), ("Good. And more.", "[happy] Good. And more."))
        self.assertNotIsInstance(cues.join(["One.", "Two."]), cues.Line)

    def test_a_line_goes_out_as_plain_json_text(self):
        self.assertEqual(json.dumps({"text": cues.read("[happy] Good.")}), '{"text": "Good."}')


class TestCatalogue(unittest.TestCase):
    def test_ids_are_unique_and_every_entry_has_a_place_for_a_face(self):
        self.assertEqual(len(cues.BY_ID), len(cues.CATALOGUE))
        for cue in cues.CATALOGUE:
            self.assertRegex(cue.id, r"^[a-z_]+$")
            self.assertEqual(cue.face, "")

    def test_diablo_never_laughs(self):
        for cue_id in ("laughing", "chuckling", "audience_laughing", "background_laughter", "crowd_laughing"):
            self.assertFalse(cues.allowed(cues.BY_ID[cue_id], personas.DIABLO), cue_id)
        self.assertTrue(cues.allowed(cues.BY_ID["chuckling"], personas.MILIM))
        line = cues.read("[laughing] Very good.")
        self.assertEqual(cues.voiced(line, personas.DIABLO), "Very good.")
        self.assertEqual(cues.voiced(line, personas.MILIM), "[laughing] Very good.")

    def test_both_charters_list_exactly_their_own_cues(self):
        for persona in (personas.DIABLO, personas.MILIM):
            self.assertIn(cues.section(persona), charter.charter(persona))
            for cue in cues.CATALOGUE:
                if cue.kind != cues.SCOPED:
                    self.assertEqual(f"[{cue.tag}]" in cues.section(persona), cues.allowed(cue, persona), (persona, cue.id))

    def test_the_section_holds_no_cue_outside_the_catalogue(self):
        import re

        for persona in (personas.DIABLO, personas.MILIM):
            for name in re.findall(r"\[([^\]]+)\]", cues.section(persona) + intro.CUES[persona]):
                self.assertTrue(cues.read(f"[{name}] x") == "x", name)
                self.assertTrue(all(cues.allowed(cues.BY_ID[i], persona) for i in cues.used(cues.read(f"[{name}] x"))), name)


class TestVoiced(unittest.TestCase):
    def test_fish_gets_its_own_spelling(self):
        self.assertEqual(cues.voiced(cues.read("It [short break] worked, [sigh] sir."), "diablo"), "It [break] worked, [sighing] sir.")

    def test_a_pair_without_its_other_half_is_left_out(self):
        self.assertEqual(cues.voiced(cues.read("A <whisper>secret."), "diablo"), "A secret.")
        self.assertEqual(cues.voiced(cues.read("A secret</whisper>."), "diablo"), "A secret.")

    def test_an_s2_model_gets_brackets_without_pairs(self):
        said = "[happy] A <whisper>secret</whisper>."
        self.assertEqual(cues.for_model(said, "s2.1-pro-free"), "[happy] A secret.")
        self.assertEqual(cues.for_model(said, "s3-pro"), said)

    def test_the_cues_go_into_the_same_words_without_their_markdown(self):
        line = cues.read('[calm] **Off**, sir.\n\n- `lamp`\n- [break] "the <soft>door</soft>" [sigh]')
        said = cues.over('Off, sir. lamp. "the door"', line)
        self.assertEqual(said.expressive, '[calm] Off, sir. lamp. [break] "the <soft>door</soft>" [sigh]')
        self.assertEqual(str(said), 'Off, sir. lamp. "the door"')
        self.assertEqual(cues.over("今日は元気です。", cues.read("[happy] 今日は[break]元気です。")).expressive, "[happy] 今日は[break] 元気です。")
        self.assertNotIsInstance(cues.over("Other words.", line), cues.Line)

    def test_kana_and_readings_still_go_in_between_the_cues(self):
        with mock.patch("hub.pronunciation.PATH", Path("/nonexistent.toml")), mock.patch("hub.localenv.get", return_value=None):
            line = cues.read("[satisfied] The build on wakaranai is done. [break] かしこまりました。")
            self.assertEqual(pronunciation.acted(line, "en", "diablo"),
                             "[satisfied] The build on わからない is done. [break] かしこまりました。")
            self.assertEqual(pronunciation.acted("Plain [1] line.", "en", "diablo"), pronunciation.whole("Plain [1] line."))


class TestSentences(unittest.TestCase):
    def test_each_sentence_keeps_its_own_cue(self):
        lines = sentences.split(cues.read("[calm] The lights are off. [sighing] All nine of them."))
        self.assertEqual(lines, ["The lights are off.", "All nine of them."])
        self.assertEqual([line.expressive for line in lines], ["[calm] The lights are off.", "[sighing] All nine of them."])

    def test_a_pair_over_two_sentences_is_closed_and_opened_again(self):
        lines = sentences.split(cues.read("<soft>Sleep well. Good night.</soft> Bye."))
        self.assertEqual([line.expressive for line in lines],
                         ["<soft>Sleep well.</soft>", "<soft>Good night.</soft>", "Bye."])

    def test_a_long_line_is_never_cut_inside_a_cue(self):
        for pad in range(190, 222):
            raw = "a" * 5 + " " + "word " * (pad // 5) + "b" * (pad % 5) + " [clear throat] and then more words follow here"
            lines = sentences.split(cues.read(raw))
            self.assertEqual(" ".join(lines), " ".join(str(cues.read(raw)).split()), pad)
            self.assertFalse(any("[" in line or "]" in line for line in lines), pad)

    def test_a_list_item_in_a_pair_gets_one_stop(self):
        lines = sentences.split(cues.read("- <soft>the lamp.</soft>\n- <slow>the door</slow>"))
        self.assertEqual(lines, ["the lamp.", "the door."])

    def test_a_pair_opened_on_its_own_line_still_closes(self):
        lines = sentences.split(cues.read("<whisper>\n\nSecret.</whisper>\n\nPlain. Again."))
        self.assertEqual([str(line) for line in lines], ["Secret.", "Plain.", "Again."])
        self.assertEqual([cues.voiced(line) for line in lines], ["<whisper> Secret.</whisper>", "Plain.", "Again."])

    def test_a_cue_before_a_list_a_heading_or_code_changes_none_of_them(self):
        raw = "[calm] 1. First thing\n[break] 2. Second\n[calm] ## Heading\n[calm] ```\ncode\n```\nDone."
        for size in (1, 3, len(raw)):
            splitter, lines = sentences.Splitter(), []
            for at in range(0, len(raw), size):
                lines += splitter.feed(raw[at:at + size])
            self.assertEqual(lines + splitter.flush(), ["[calm] First thing.", "[break] Second.", "Done."])

    def test_an_abbreviation_in_a_pair_does_not_end_the_sentence(self):
        self.assertEqual([str(line) for line in sentences.split(cues.read("<emphasis>Dr. Example</emphasis> called."))],
                         ["Dr. Example called."])

    def test_a_cue_alone_goes_to_the_next_line(self):
        lines = sentences.split(cues.read("[happy]\nGood news."))
        self.assertEqual(lines, ["Good news."])
        self.assertEqual(lines[0].expressive, "[happy] Good news.")

    def test_the_rest_keeps_its_cues_and_matches_lines_by_their_words(self):
        rest = sentences.unsaid(cues.read("[calm] On it. [happy] All done."), ["On it."])
        self.assertEqual((rest, rest.expressive), ("All done.", "[happy] All done."))


class TestTurn(unittest.TestCase):
    def delta(self, text):
        return {"type": "stream_event", "parent_tool_use_id": None,
                "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}}

    def test_any_brain_text_is_read_once(self):
        turn = brains.Turn(text="[happy] Good.")
        self.assertEqual((turn.text, turn.text.expressive), ("Good.", "[happy] Good."))
        turn.text = "See [1]."
        self.assertEqual(turn.text, "See [1].")

    def test_streamed_lines_carry_their_cues_whatever_the_chunks(self):
        text = "[satisfied] The lights are off. [break] Good night, sir."
        for step in (1, 4, 50):
            events = [self.delta(text[at:at + step]) for at in range(0, len(text), step)] + [{"type": "result", "result": text}]
            result, heard = read_events(events)
            self.assertEqual([h[0] for h in heard], ["The lights are off.", "Good night, sir."])
            self.assertEqual([h[0].expressive for h in heard], ["[satisfied] The lights are off.", "[break] Good night, sir."])
            self.assertEqual((result.text, result.text.expressive), ("The lights are off. Good night, sir.", text))

    def test_a_pair_in_the_quick_line_goes_whole(self):
        line = intro.tidy("<whisper>On it</whisper>, sir.")
        self.assertEqual((str(line), line.expressive), ("On it, sir.", "On it, sir."))

    def test_the_quick_line_keeps_the_cue_it_opens_with(self):
        line = intro.tidy('"[curious] Looking into it."')
        self.assertEqual((line, line.expressive), ("Looking into it.", "[curious] Looking into it."))
        self.assertEqual(intro.tidy("[curious]"), "")
        for persona in (personas.DIABLO, personas.MILIM):
            self.assertNotIn("{cues}", intro.system(persona))


class HubCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        voiced._pending.clear()
        fishaudio._paid["refused_until"] = 0.0
        self.addCleanup(fishaudio._paid.update, {"refused_until": 0.0})
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for patched in (mock.patch("hub.pronunciation.PATH", Path("/nonexistent.toml")),
                        mock.patch("hub.localenv.get", return_value=None)):
            patched.start()
            self.addCleanup(patched.stop)
        self.client = TestClient(server.app)


class TestStored(HubCase):
    def test_both_versions_are_kept_and_an_ordinary_message_has_one(self):
        reply = db.add_message("voice", "assistant", cues.read("[happy] Good."), {"section": "diablo"})
        his = db.add_message("voice", "user", "[happy] is a cue", {"section": "diablo"})
        self.assertEqual((db.get_message(reply)["text"], db.get_message(reply)["expressive"]), ("Good.", "[happy] Good."))
        self.assertEqual((db.get_message(his)["text"], db.get_message(his)["expressive"]), ("[happy] is a cue", None))

    def test_search_reads_the_normal_text(self):
        db.add_message("voice", "assistant", cues.read("[satisfied] The lamp is off."), {"section": "diablo"})
        self.assertEqual(len(db.history(words=["lamp"])), 1)
        self.assertEqual(db.history(words=["satisfied"]), [])

    def test_an_old_database_gets_the_columns_and_keeps_its_messages(self):
        path = Path(self.tmp.name) / "old.db"
        old = sqlite3.connect(path)
        old.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, ts REAL, source TEXT, role TEXT, text TEXT, meta TEXT)")
        old.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (1.0, 'phone', 'assistant', 'An old [1] line.', "
                    "'{\"section\": \"diablo\"}')")
        old.commit()
        old.close()
        for _ in range(2):
            db.init(str(path))
            row = db.get_message(1)
            self.assertEqual((row["text"], row["expressive"], row["voiced"]), ("An old [1] line.", None, None))
        body = self.client.get("/v1/sections/diablo/messages", headers=HEADERS).json()
        shown = body["messages"][0]
        self.assertEqual((shown["text"], shown["expressive"], shown["voice"]), ("An old [1] line.", None, None))
        self.assertTrue(db.add_voiced(1, [voiced.row("An old line.", "fish", "s3-pro")]))

    def test_a_replay_from_the_standby_keeps_both_versions(self):
        rows, _ = standby.clean_replay([
            {"id": 5000, "ts": 9.0, "source": "voice", "role": "assistant", "text": "Good.", "expressive": "[happy] Good.",
             "meta": {"section": "diablo"}, "voiced": [voiced.row("[happy] Good.", "fish", "s3-pro", "desk", 9.0)]}], [])
        db.replay(rows, [])
        stored = db.get_message(5000)
        self.assertEqual(stored["expressive"], "[happy] Good.")
        self.assertEqual(voiced.summary(stored["voiced"])["model"], "s3-pro")


class TestChat(HubCase):
    def turn(self, said, final, client_id="c-1", during=None):
        async def ask(conv, text, **kwargs):
            for line in said:
                await kwargs["on_say"](line)
            if during:
                during()
            return brains.Turn(text=final, backend="claude", first_text=said[0] if said else "", said=list(said))

        with mock.patch.object(server.brains, "ask", side_effect=ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={
                "text": "lights", "source": "voice", "stream": True, "client_id": client_id})
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    def report(self, lines, client_id="c-1", headers=HEADERS):
        return self.client.post("/v1/voice/sent", headers=headers, json={"client_id": client_id, "lines": lines})

    def test_the_stream_and_the_answer_carry_both_versions(self):
        lines = self.turn([cues.read("[calm] The lights are off.")], "[calm] The lights are off. [happy] All nine.")
        self.assertEqual(lines[1], {"say": "The lights are off.", "expressive": "[calm] The lights are off."})
        done = lines[-1]["done"]
        self.assertEqual((done["reply"], done["expressive"]),
                         ("The lights are off. All nine.", "[calm] The lights are off. [happy] All nine."))
        self.assertEqual((done["rest"], done["rest_expressive"]), ("All nine.", "[happy] All nine."))
        for path in ("/v1/sections/diablo/messages", "/v1/history"):
            shown = next(m for m in self.client.get(path, headers=HEADERS).json()["messages"] if m["role"] == "assistant")
            self.assertEqual((shown["text"], shown["expressive"]), (done["reply"], done["expressive"]), path)

    def test_a_reply_without_cues_streams_as_before(self):
        lines = self.turn([cues.read("Off, sir.")], "Off, sir.")
        self.assertEqual(lines[1], {"say": "Off, sir."})
        self.assertNotIn("expressive", lines[-1]["done"])

    def test_what_the_desk_said_is_kept_with_the_reply(self):
        row = {"text": "[calm] The lights are off.", "engine": "fish", "model": "s3-pro", "at": 5.0}

        def early():
            self.assertFalse(self.report([row]).json()["stored"])

        done = self.turn([cues.read(row["text"])], "[calm] The lights are off. All nine.", during=early)[-1]["done"]
        fallback = {"text": "All nine.", "engine": "cartesia", "model": "sonic", "at": 6.0}
        self.assertTrue(self.report([fallback]).json()["stored"])
        self.assertTrue(self.report([fallback]).json()["stored"])
        shown = next(m for m in self.client.get("/v1/sections/diablo/messages", headers=HEADERS).json()["messages"]
                     if m["id"] == done["id"])
        self.assertEqual(shown["voice"], {"engine": "fish", "model": "s3-pro", "cues": True,
                                          "text": "[calm] The lights are off. All nine."})
        self.assertEqual([r["where"] for r in db.get_message(done["id"])["voiced"]], ["desk", "desk"])

    def test_a_long_line_the_hub_said_is_kept_whole(self):
        self.assertEqual(len(voiced.row("a" * 3500, "fish")["text"]), 3500)

    def test_only_the_hub_token_reports(self):
        server.app.dependency_overrides[server.require_token] = lambda: {"device": "phone"}
        self.addCleanup(server.app.dependency_overrides.clear)
        self.assertEqual(self.report([]).status_code, 403)

    def test_the_catalogue_is_served(self):
        served = self.client.get("/v1/voice/cues", headers=HEADERS).json()["cues"]
        self.assertEqual(len(served), len(cues.CATALOGUE))
        self.assertIn({"id": "chuckling", "kind": "sound", "tag": "chuckling", "personas": ["milim"], "face": ""}, served)


class TestHubVoices(HubCase):
    LINE = cues.read("[calm] Off, sir. <soft>Sleep well.</soft>")

    def fish(self, *answers):
        settings.set_setting("fish.api_key", "k")
        settings.set_setting("tts.order", "fish,cartesia")
        client = FakeClient(*answers)
        patch = mock.patch.object(fishaudio, "_client", return_value=client)
        patch.start()
        self.addCleanup(patch.stop)
        return client

    def test_fish_gets_the_cues_and_the_record_says_so(self):
        client, sent = self.fish(FakeStream(lines=fish_events("Off."))), []
        tts.speak(self.LINE, origin="phone", persona="diablo", sent=sent)
        self.assertEqual(client.calls[0]["json"]["text"], "[calm] Off, sir. <soft>Sleep well.</soft>")
        self.assertEqual((sent[0]["engine"], sent[0]["model"], sent[0]["text"]),
                         ("fish", "s3-pro", "[calm] Off, sir. <soft>Sleep well.</soft>"))

    def test_the_setting_turns_them_off(self):
        client = self.fish(FakeStream(lines=fish_events("Off.")))
        settings.set_setting(cues.KEY, "off")
        tts.speak(self.LINE, origin="phone", persona="diablo")
        self.assertEqual(client.calls[0]["json"]["text"], "Off, sir. Sleep well.")

    def test_a_fallback_voice_never_gets_a_cue(self):
        self.fish(FakeStream(503, body={"message": "busy"}))
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "c")
        sent = []
        with mock.patch.object(tts, "_cartesia", return_value=(pcm(0.1), [("Off.", 0.0, 0.1)])) as cartesia:
            tts.speak(self.LINE, origin="phone", persona="diablo", sent=sent)
        for call in cartesia.call_args_list:
            self.assertFalse(cues.has(" ".join(str(arg) for arg in call.args)))
        self.assertEqual((sent[0]["engine"], sent[0]["text"]), ("cartesia", "Off, sir. Sleep well."))

    def test_the_phone_speaks_the_cues_and_the_reply_remembers(self):
        self.fish(FakeStream(lines=fish_events("Off.")))
        reply = db.add_message("phone", "assistant", self.LINE, {"section": "diablo"})
        answer = self.client.post("/v1/speech", headers=HEADERS, json={
            "text": str(self.LINE), "expressive": self.LINE.expressive, "persona": "diablo", "message": reply})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(db.get_message(reply)["voiced"][0]["text"], "[calm] Off, sir. <soft>Sleep well.</soft>")
        self.assertEqual(db.get_message(reply)["voiced"][0]["where"], "phone")

    def test_the_reply_named_is_enough_for_its_cues(self):
        client = self.fish(FakeStream(lines=fish_events("Off.")))
        reply = db.add_message("phone", "assistant", cues.read("[calm] **Off**, sir."), {"section": "diablo"})
        with mock.patch.object(server, "publish") as publish:
            self.client.post("/v1/speech", headers=HEADERS, json={"text": "Off, sir.", "persona": "diablo", "message": reply})
        self.assertEqual(client.calls[0]["json"]["text"], "[calm] Off, sir.")
        event = publish.call_args.args[0]
        self.assertEqual((event["kind"], event["id"], event["section"], event["voice"]["model"]), ("voiced", reply, "diablo", "s3-pro"))

    def test_expressive_words_that_differ_are_ignored(self):
        client = self.fish(FakeStream(lines=fish_events("Off.")))
        self.client.post("/v1/speech", headers=HEADERS, json={"text": "Off, sir.", "expressive": "[calm] Something else."})
        self.assertEqual(client.calls[0]["json"]["text"], "Off, sir.")


if __name__ == "__main__":
    unittest.main()
