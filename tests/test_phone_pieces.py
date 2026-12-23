import array
import base64
import io
import json
import math
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import cues, db, duty, fishaudio, oggopus, settings, shots, speechframes, stt, sttlines, tts, usage
from tests import fakevoice
from tests.test_fish_tts import FakeClient, FakeStream


def tone(seconds, rate=16000, level=8000):
    return array.array("h", (int(level * math.sin(at * 2 * math.pi * 220 / rate)) for at in range(int(seconds * rate)))).tobytes()


def packets_of(pcm, rate=16000):
    return [packet for _, some in oggopus.encode(iter([pcm]), rate, tts._ffmpeg()) for packet in some]


def ogg_events(data, pieces=3):
    size = len(data) // pieces + 1
    return ["data: " + json.dumps({"event": "audio", "audio_base64": base64.b64encode(data[at:at + size]).decode()})
            for at in range(0, len(data), size)]


def read_frames(data):
    out, at = [], 0
    while at < len(data):
        size = int.from_bytes(data[at + 1:at + 3], "big")
        out.append((chr(data[at]), data[at + 3:at + 3 + size]))
        at += 3 + size
    return out


class OggCase(unittest.TestCase):
    def test_a_file_made_of_packets_plays_as_long_as_they_do(self):
        packets = packets_of(tone(1.5))
        self.assertIn(len(packets), range(75, 78))
        data = oggopus.ogg(packets)
        with wave.open(io.BytesIO(oggopus.to_wav(data, tts._ffmpeg()))) as clip:
            self.assertEqual(clip.getframerate(), 16000)
            self.assertAlmostEqual(clip.getnframes() / 16000, 1.5, delta=0.03)
            self.assertGreater(max(array.array("h", clip.readframes(clip.getnframes()))), 6000)
        self.assertAlmostEqual(usage.audio_seconds(data), 1.5, delta=0.05)

    def test_a_stream_comes_apart_the_same_however_it_is_cut(self):
        packets = [bytes([at % 256]) * (at * 37 % 700 + 1) for at in range(130)]
        data = oggopus.ogg(packets, preskip=99)
        for step in (1, 61, 4096, len(data)):
            reader = oggopus.Reader()
            found = [packet for at in range(0, len(data), step) for packet in reader.feed(data[at:at + step])]
            self.assertEqual(found, packets)
            self.assertEqual(reader.preskip, 99)

    def test_packets_behind_their_lengths_leave_a_torn_one_out(self):
        packets = [b"a", b"b" * 300]
        whole = oggopus.joined(packets)
        self.assertEqual(oggopus.split(whole), (packets, len(whole)))
        self.assertEqual(oggopus.split(whole[:-1]), ([b"a"], 3))

    def test_a_voice_that_breaks_off_while_it_is_squeezed_is_not_taken_for_whole(self):
        def broken():
            yield tone(0.5, 24000)
            raise ValueError("broke off")

        with self.assertRaises(ValueError):
            list(oggopus.encode(broken(), 24000, tts._ffmpeg()))


class Server(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from hub import server

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.server = server
        self.client = TestClient(server.app)
        server.app.dependency_overrides[server.require_token] = lambda: {"master": False, "device": {"id": 7, "name": "phone"}}
        self.addCleanup(server.app.dependency_overrides.clear)
        self.addCleanup(sttlines._lines.clear)
        self.addCleanup(shots._shots.clear)
        fishaudio._paid["refused_until"] = 0.0
        alone = mock.patch.object(duty, "is_standby", return_value=False)
        alone.start()
        self.addCleanup(alone.stop)


class LineCase(Server):
    def piece(self, at, data, read="", kind="opus", **headers):
        return self.client.post("/v1/stt/line/one", content=data, headers={
            "X-Stt-At": str(at), "X-Stt-Kind": kind, "X-Stt-Read": read, "X-Stt-For": "phone", **headers})

    def test_the_words_are_read_from_the_pieces_and_the_end_alone_is_sent_last(self):
        packets = packets_of(tone(1.0))
        first, rest = oggopus.joined(packets[:20]), oggopus.joined(packets[20:])
        heard = []

        def transcribe(data, name, skip, caller, own=False, **more):
            heard.append((name, caller, own, oggopus.to_wav(data, tts._ffmpeg())))
            return "lights off", "en", "local"

        with mock.patch.object(stt, "transcribe_from", side_effect=transcribe):
            self.assertEqual(self.piece(0, first).json(), {"have": len(first)})
            early = self.piece(len(first), b"", "early").json()
            last = self.piece(len(first), rest, "last").json()
        self.assertEqual((early["text"], early["backend"], early["have"]), ("lights off", "local", len(first)))
        self.assertEqual(last["have"], len(first) + len(rest))
        self.assertEqual([one[:3] for one in heard], [("line.ogg", "phone", True), ("line.ogg", "phone", False)])
        self.assertAlmostEqual((len(heard[1][3]) - len(heard[0][3])) / 32000, 0.6, delta=0.05)

    def test_a_piece_sent_twice_changes_nothing_and_a_lost_one_is_asked_for(self):
        self.assertEqual(self.piece(0, b"\0\1a\0\1b").json()["have"], 6)
        self.assertEqual(self.piece(0, b"\0\1a\0\1b").json()["have"], 6)
        self.assertEqual(self.piece(3, b"\0\1b\0\1c").json()["have"], 9)
        self.assertEqual(self.piece(30, b"\0\1z", "last").json(), {"have": 9, "missing": True})

    def test_samples_become_a_wav_for_those_who_need_one(self):
        with mock.patch.object(stt, "transcribe_from", return_value=("hm", "en", "local")) as asked:
            self.piece(0, tone(0.2), kind="pcm")
            self.piece(len(tone(0.2)), tone(0.1), "last", kind="pcm")
        data, name = asked.call_args.args[:2]
        with wave.open(io.BytesIO(data)) as clip:
            self.assertEqual((clip.getframerate(), clip.getnframes(), name), (16000, 4800, "line.wav"))

    def test_without_a_whisper_of_his_own_nothing_is_read_early(self):
        with mock.patch.object(stt, "configured", return_value=[]):
            answer = self.piece(0, b"\0\1a", "early")
        self.assertEqual((answer.status_code, answer.json()["early"]), (200, False))

    def test_a_line_that_was_read_to_its_end_is_not_kept(self):
        with mock.patch.object(stt, "transcribe_from", side_effect=stt.TranscriptionError("no backend")):
            self.assertEqual(self.piece(0, b"\0\1a", "last").status_code, 503)
        self.assertEqual(len(sttlines._lines), 1, "nobody has its words yet")
        with mock.patch.object(stt, "transcribe_from", return_value=("hm", "en", "local")):
            self.piece(3, b"\0\1b", "early")
            self.assertEqual(len(sttlines._lines), 1, "he may go on")
            self.assertEqual(self.piece(6, b"\0\1c", "last").json()["text"], "hm")
        self.assertEqual(sttlines._lines, {})
        self.assertEqual(self.piece(9, b"\0\1d", "last").json(), {"have": 0, "missing": True})

    def test_a_line_whose_words_came_as_a_turn_is_not_kept(self):
        sttlines.add("7", "one", 0, b"abc", 100)
        sttlines.add("8", "one", 0, b"abc", 100)
        line = {"text": "lights off", "source": "phone", "client_id": "p1"}
        with mock.patch.object(self.server, "chat_turn", return_value={"reply": "Done."}):
            self.client.post("/v1/chat", json=line)
            self.assertEqual(len(sttlines._lines), 2, "a typed line ends none")
            self.assertEqual(self.client.post("/v1/chat", json={**line, "input": "voice", "client_id": "p2"}).status_code, 200)
        self.assertEqual(list(sttlines._lines), [("8", "one")])

    def test_a_line_is_the_devices_own_and_goes_after_a_while(self):
        sttlines.add("7", "one", 0, b"abc", 100, now=0.0)
        self.assertEqual(sttlines.clip("8", "one", "pcm", 3)[0], b"")
        sttlines.add("7", "two", 0, b"abc", 100, now=sttlines.IDLE_S + 1)
        self.assertEqual(sttlines.clip("7", "one", "pcm", 3)[0], b"")
        with self.assertRaises(sttlines.TooLong):
            sttlines.add("7", "two", 3, b"x" * 98, 100, now=sttlines.IDLE_S + 2)

    def test_nonsense_is_refused(self):
        for at, read, kind in (("x", "", "opus"), ("-1", "", "opus"), ("0", "now", "opus"), ("0", "", "mp3")):
            self.assertEqual(self.piece(at, b"abc", read, kind).status_code, 400)

    def test_the_phone_is_told_what_it_may_send_and_when_a_command_is_over(self):
        settings.set_setting("ears.silence_short_s", "0.7")
        with mock.patch.object(stt, "warm") as warmed:
            still = self.client.post("/v1/stt/warm").json()
            settings.set_setting("voice.short_quiet", "on")
            answer = self.client.post("/v1/stt/warm").json()
            settings.set_setting("ears.silence_short_s", "0.1")
            low = self.client.post("/v1/stt/warm").json()
        self.assertEqual(still, {"ok": True, "lines": ["opus", "pcm"]})
        self.assertEqual(answer, {"ok": True, "lines": ["opus", "pcm"], "short_ms": 700})
        self.assertEqual(low["short_ms"], 500)
        self.assertEqual(warmed.call_count, 3)


class PictureCase(Server):
    def test_a_picture_sent_ahead_goes_with_the_line_that_names_it(self):
        ref = self.client.post("/v1/chat/picture", content=b"jpeg bytes", headers={"Content-Type": "image/jpeg"}).json()["ref"]
        body = self.server.ChatIn(text="what is this", images=[{"ref": ref}])
        self.server.hold_pictures(body)
        shots._shots.clear()
        _, images = self.server.client_context(body)
        self.assertEqual(images, [(b"jpeg bytes", "image/jpeg")])
        self.assertEqual(self.client.post("/v1/chat/picture", content=b"x", headers={"Content-Type": "text/html"}).status_code, 415)
        shots._shots[ref] = (b"jpeg bytes", "image/jpeg", 0.0)
        self.assertIsNone(shots.find(ref, now=10 ** 9))

    def test_a_line_with_a_picture_the_hub_does_not_have_is_refused_before_anything_runs(self):
        from hub import headstart

        for more in ({}, {"stream": True}, {"stream": True, "tentative": True}):
            with mock.patch.object(self.server, "chat_turn") as turn, mock.patch.object(headstart, "begin") as begin:
                answer = self.client.post("/v1/chat", json={"text": "what is this", "source": "phone", "input": "voice", "client_id": "p1",
                                                            "images": [{"ref": "gone"}], **more})
            self.assertEqual((answer.status_code, answer.json()), (409, {"detail": "no such picture"}), more)
            turn.assert_not_called()
            begin.assert_not_called()
        self.assertEqual(db.get_messages(10), [])
        self.assertEqual(self.server.RUNNING, set())


class SpeechCase(Server):
    def setUp(self):
        super().setUp()
        settings.set_setting("fish.api_key", "test-key")
        settings.set_setting("tts.order", "fish,cartesia")
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "c")
        quiet = mock.patch.object(self.server.feelings, "track", return_value=[[0, "happy"]])
        quiet.start()
        self.addCleanup(quiet.stop)
        self.packets = packets_of(tone(1.0, 24000), 24000)
        self.ogg = oggopus.ogg(self.packets, rate=24000)

    def say(self, *answers, **body):
        client = FakeClient(*answers)
        with mock.patch.object(fishaudio, "_client", return_value=client):
            answer = self.client.post("/v1/speech/stream", json={"text": "Lights on, sir.", **body})
        return answer, client

    def test_fish_sends_opus_and_the_phone_gets_its_packets(self):
        answer, client = self.say(FakeStream(lines=ogg_events(self.ogg)))
        self.assertEqual(answer.headers["content-type"], speechframes.TYPE)
        frames = read_frames(answer.content)
        self.assertEqual(frames[0][0], "h")
        self.assertEqual(json.loads(frames[0][1]), {"codec": "opus", "rate": 48000, "skip": oggopus.PRESKIP})
        self.assertEqual([data for letter, data in frames if letter == "s"], self.packets)
        self.assertEqual([json.loads(data) for letter, data in frames if letter == "f"], [[[0, "happy"]]])
        self.assertEqual(frames[-1], ("e", b""))
        asked = client.calls[0]["json"]
        self.assertEqual((asked["format"], asked["sample_rate"], asked["opus_bitrate"]), ("opus", 48000, 32000))
        self.assertEqual(db.usage_totals(0)["fish"]["units"], len("Lights on, sir."))

    def test_a_voice_that_fails_before_a_sound_hands_the_line_on(self):
        voice = fakevoice.Voice()
        with mock.patch.object(tts.httpx, "stream", voice.stream):
            answer, _ = self.say(FakeStream(400, body={"message": "no"}))
        frames = read_frames(answer.content)
        self.assertEqual(json.loads(frames[0][1])["codec"], "opus")
        wav = oggopus.to_wav(oggopus.ogg([data for letter, data in frames if letter == "s"]), tts._ffmpeg())
        self.assertAlmostEqual((len(wav) - 44) / 32000, len(fakevoice.said("Lights on, sir.", "en")[0]) / 48000, delta=0.05)
        self.assertEqual(frames[-1][0], "e")
        self.assertEqual(voice.sent[0]["transcript"], "Lights on, sir.")

    def test_a_voice_that_breaks_off_leaves_the_end_out_and_is_not_said_again(self):
        whole = oggopus.ogg(packets_of(tone(3.0, 24000), 24000), rate=24000)
        broken = ogg_events(whole)[:2] + ["data: " + json.dumps({"event": "error", "message": "gone"})]
        with mock.patch.object(tts.httpx, "stream") as other:
            answer, client = self.say(FakeStream(lines=broken))
        frames = read_frames(answer.content)
        self.assertEqual(answer.status_code, 200)
        self.assertGreater(len(frames), 10)
        self.assertNotIn("e", [letter for letter, _ in frames])
        other.assert_not_called()
        self.assertEqual(len(client.calls), 1)

    def test_no_voice_at_all_is_502(self):
        with mock.patch.object(tts.httpx, "stream", side_effect=httpx.ConnectError("down")):
            answer, _ = self.say(FakeStream(400, body={"message": "no"}))
        self.assertEqual(answer.status_code, 502)

    def test_a_box_without_ffmpeg_sends_the_samples_as_they_are(self):
        settings.set_setting("tts.order", "cartesia")
        with mock.patch.object(tts.httpx, "stream", fakevoice.Voice().stream), \
                mock.patch.object(tts, "_ffmpeg", side_effect=ImportError("none")):
            answer, _ = self.say(FakeStream())
        frames = read_frames(answer.content)
        self.assertEqual(json.loads(frames[0][1]), {"codec": "pcm", "rate": 24000, "skip": 0})
        self.assertEqual(b"".join(data for letter, data in frames if letter == "s"), fakevoice.said("Lights on, sir.", "en")[0])

    def test_a_sentence_said_before_its_reply_is_stored_is_kept_with_it(self):
        self.say(FakeStream(lines=ogg_events(self.ogg)), client_id="line-1")
        reply = db.add_message("phone", "assistant", "Lights on, sir.", {"client_id": "line-1"})
        self.server.voiced_lines.stored("line-1", reply)
        [row] = db.get_message(reply)["voiced"]
        self.assertEqual((row["text"], row["engine"], row["where"]), ("Lights on, sir.", "fish", "phone"))

    def test_a_stretch_of_a_reply_keeps_the_cues_that_fall_in_it(self):
        reply = cues.read("[satisfied] It is done, sir. The tea waits. [sighing] The cat does not <soft>care</soft>.")
        reply_id = db.add_message("phone", "assistant", reply, {})
        for text, sent in (("It is done, sir.", "[satisfied] It is done, sir."), ("The tea waits.", "The tea waits."),
                           ("The cat does not care.", "[sighing] The cat does not <soft>care.</soft>")):
            _, client = self.say(FakeStream(lines=ogg_events(self.ogg)), text=text, message=reply_id)
            self.assertEqual(client.calls[0]["json"]["text"], sent)
        self.assertEqual(cues.part_of("Another line.", reply), "Another line.")

    def test_a_recording_in_a_line_comes_whole(self):
        wav = tts._wav_of(tone(0.4, 24000))
        with mock.patch.object(self.server.parts, "ask", side_effect=lambda name, *more: ("a", b"b", "c") if name == "recording in" else None), \
                mock.patch.object(tts, "around", return_value=wav) as said:
            answer, _ = self.say(FakeStream())
        self.assertEqual(said.call_args.args[:3], ("a", b"b", "c"))
        self.assertEqual(len([1 for letter, _ in read_frames(answer.content) if letter == "s"]) // 5, 4)


if __name__ == "__main__":
    unittest.main()
