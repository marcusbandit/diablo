import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, personas, settings
from hub.parts.voices import voicebook
from voice import ears
from voice import tts

HIM = "678035d6b95945398596c1137bbde937"
CALM = "4ded85577e3243dcae310903d0ae75cc"
HER = "91f2fedea8bc4465a6c668b2776be809"
PLAY = "e9b134e4c0b547a3894793be502314f1"
NEW = "0123456789abcdef0123456789abcdef"

CATALOGUE = [
    {"id": HIM, "name": "Deep villain", "gender": "male", "moods": ["sexiest", "dramatic"], "speed": 1.22},
    {"id": CALM, "name": "British butler", "gender": "male", "moods": ["formal", "calm"], "speed": 0.98},
    {"id": HER, "name": "British lady", "gender": "female", "moods": ["formal", "calm"], "speed": 1.15},
    {"id": PLAY, "name": "Jasphina", "gender": "female", "moods": ["playful"], "speed": 1.06},
]


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.path = str(Path(self.tmp.name) / "voices.json")
        voicebook.save(CATALOGUE, self.path)
        patcher = mock.patch.dict(os.environ, {"DIABLO_VOICES": self.path})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_load_drops_entries_without_an_id_or_gender_and_repeats(self):
        Path(self.path).write_text(json.dumps({"voices": CATALOGUE + [
            {"id": "short", "gender": "male"}, {"id": NEW, "gender": "robot"}, dict(CATALOGUE[0], name="again")]}))
        self.assertEqual([entry["id"] for entry in voicebook.load()], [HIM, CALM, HER, PLAY])

    def test_missing_file_is_an_empty_catalogue(self):
        self.assertEqual(voicebook.load(str(Path(self.tmp.name) / "none.json")), [])

    def test_find_stays_within_the_personas_gender(self):
        entries = voicebook.load()
        self.assertEqual(voicebook.find(entries, personas.DIABLO, "sexiest")["id"], HIM)
        self.assertIsNone(voicebook.find(entries, personas.DIABLO, "playful"))
        self.assertEqual(voicebook.find(entries, personas.MILIM, "playful")["id"], PLAY)
        self.assertEqual(voicebook.find(entries, personas.MILIM, "british lady")["id"], HER)
        self.assertEqual(voicebook.find(entries, personas.DIABLO, CALM)["id"], CALM)
        self.assertIsNone(voicebook.find(entries, personas.DIABLO, HER))

    def test_the_default_is_kenjiro_tsuda_for_diablo(self):
        self.assertEqual(voicebook.speaking(personas.DIABLO),
                         {"persona": "diablo", "id": HIM, "name": "Deep villain", "speed": "1.22"})

    def test_a_pick_is_spoken_once_then_the_default_returns(self):
        self.assertIn("British butler", voicebook.choose({"mood": "calm"}, personas.DIABLO))
        found = voicebook.speaking(personas.DIABLO)
        self.assertEqual((found["id"], found["speed"], found.get("once")), (CALM, "0.98", True))
        self.assertEqual(voicebook.take(personas.DIABLO)["id"], CALM)
        self.assertEqual(voicebook.speaking(personas.DIABLO)["id"], HIM)
        self.assertNotIn("once", voicebook.speaking(personas.DIABLO))

    def test_a_pick_for_one_persona_leaves_the_other_alone(self):
        voicebook.choose({"mood": "playful"}, personas.MILIM)
        self.assertEqual(voicebook.speaking(personas.DIABLO)["id"], HIM)
        self.assertEqual(voicebook.speaking(personas.MILIM)["id"], PLAY)

    def test_a_pick_in_a_spoken_turn_is_for_that_turns_reply_only(self):
        voicebook.choose({"mood": "calm"}, personas.DIABLO, turn=7)
        self.assertEqual(voicebook.speaking(personas.DIABLO, turn=8)["id"], HIM)
        self.assertEqual(voicebook.take(personas.DIABLO, turn=8)["id"], HIM)
        self.assertEqual(voicebook.take(personas.DIABLO, turn=7)["id"], CALM)
        self.assertEqual(voicebook.speaking(personas.DIABLO, turn=7)["id"], HIM)

    def test_a_pick_from_a_typed_turn_waits_for_the_next_spoken_reply(self):
        voicebook.choose({"mood": "calm"}, personas.DIABLO)
        self.assertEqual(voicebook.take(personas.DIABLO, turn=9)["id"], CALM)

    def test_the_catalogue_is_read_again_when_it_changes(self):
        self.assertEqual(len(voicebook.load()), 4)
        voicebook.save(CATALOGUE[:1], self.path)
        os.utime(self.path, ns=(1, 2))
        self.assertEqual(len(voicebook.load()), 1)

    def test_an_unreachable_fish_still_adds_the_voice(self):
        def measure(vid):
            raise OSError("unreachable")
        voicebook.add({"fish_id": NEW, "gender": "male"}, personas.DIABLO, info=lambda vid: {}, measure=measure)
        self.assertNotIn("speed", voicebook.entry_for(voicebook.load(), NEW))

    def test_a_locked_desk_may_pick_but_not_keep(self):
        from hub import lockguard
        self.assertTrue(lockguard.allowed("choose_voice", {"mood": "calm"}))
        self.assertFalse(lockguard.allowed("choose_voice", {"mood": "calm", "keep": True}))

    def test_an_old_pick_lapses(self):
        voicebook.pick(personas.DIABLO, {"id": CALM}, now=1000.0)
        self.assertIsNone(voicebook.pending(personas.DIABLO, now=1000.0 + voicebook.PICK_TTL_S + 1))

    def test_keep_writes_the_plain_setting_and_moves_the_pace(self):
        settings.set_setting("fish.speed", "1.342")
        self.assertIn("default", voicebook.choose({"voice": "British butler", "keep": True}, personas.DIABLO))
        self.assertEqual(settings.get("fish.voice_id"), CALM)
        self.assertEqual((settings.get("fish.base_speed"), settings.get("fish.speed")), ("0.98", "1.08"))
        self.assertAlmostEqual(voicebook.multiplier(personas.DIABLO), 1.1, places=2)
        self.assertEqual(personas.voiced(settings.get_all(), personas.DIABLO)["fish.speed"], "1.08")
        self.assertEqual(voicebook.speaking(personas.DIABLO)["id"], CALM)
        self.assertNotIn("once", voicebook.speaking(personas.DIABLO))

    def test_no_mood_lists_only_her_voices(self):
        listed = voicebook.choose({}, personas.MILIM)
        self.assertIn("Jasphina", listed)
        self.assertNotIn("Deep villain", listed)

    def test_an_unknown_mood_says_so_and_lists(self):
        self.assertIn("no male voice fits", voicebook.choose({"mood": "sleepy"}, personas.DIABLO))

    def test_the_pace_follows_the_personas_multiplier(self):
        settings.set_setting("fish.speed", "1.342")
        voicebook.choose({"mood": "calm"}, personas.DIABLO)
        self.assertEqual(voicebook.speaking(personas.DIABLO)["speed"], "1.08")

    def test_a_voice_without_a_pace_uses_the_personas(self):
        self.assertEqual(voicebook.spec(personas.MILIM, NEW)["speed"], "1.15")

    def test_add_reads_fish_and_measures_the_pace(self):
        info = lambda vid: {"title": "Night Owl", "languages": ["en"], "tags": ["female", "calm", "breathy"]}
        said = voicebook.add({"fish_id": f"https://fish.audio/m/{NEW}/", "moods": "soft, calm"}, personas.DIABLO,
                             info=info, measure=lambda vid: 1.1)
        self.assertIn("added Night Owl as a female voice", said)
        entry = voicebook.entry_for(voicebook.load(), NEW)
        self.assertEqual((entry["gender"], entry["moods"], entry["language"], entry["speed"]),
                         ("female", ["soft", "calm"], "en", 1.1))

    def test_add_falls_back_to_the_speaking_personas_gender(self):
        voicebook.add({"fish_id": NEW}, personas.DIABLO, info=lambda vid: {}, measure=lambda vid: None)
        self.assertEqual(voicebook.entry_for(voicebook.load(), NEW)["gender"], "male")

    def test_add_refuses_a_bad_id_and_removes(self):
        self.assertIn("32 hex", voicebook.add({"fish_id": "nope"}, personas.DIABLO))
        self.assertEqual(voicebook.add({"fish_id": PLAY, "remove": True}, personas.DIABLO), "removed from the catalogue")
        self.assertIsNone(voicebook.entry_for(voicebook.load(), PLAY))

    def test_vibes_come_now_and_then_and_can_be_switched_off(self):
        class Rolls:
            def __init__(self, value):
                self.value = value

            def random(self):
                return self.value

        self.assertIn("dramatic", voicebook.vibes_line(personas.DIABLO, rng=Rolls(0.01)))
        self.assertEqual(voicebook.vibes_line(personas.DIABLO, rng=Rolls(0.9)), "")
        settings.set_setting("voice.vibes", "off")
        self.assertEqual(voicebook.vibes_line(personas.DIABLO, rng=Rolls(0.01)), "")

    def test_calibrate_scales_the_reference_pace(self):
        def say(voice):
            seconds = 20.0 if voice == voicebook.REFERENCE[0] else 25.0
            return [("w", 0.0, 0.1), ("w", 1, 1.1), ("w", 2, 2.1), ("w", 3, 3.1), ("w", 4, seconds)]
        self.assertEqual(voicebook.calibrate(NEW, "key", say=say), 1.22)


class Desk(unittest.TestCase):
    def test_the_hubs_voice_beats_the_settings_copy(self):
        speaker = tts.Speaker({}, None, spawn=lambda *a: None)
        speaker.use_voice({"persona": "diablo", "id": CALM, "speed": "0.98", "once": True})
        self.assertEqual(speaker.voiced({"fish.voice_id": HIM})["fish.voice_id"], CALM)
        speaker.persona = personas.MILIM
        self.assertEqual(speaker.voiced({})["fish.voice_id"], HER)
        speaker.persona = personas.DIABLO
        speaker.settle()
        self.assertEqual(speaker.voiced({"fish.voice_id": HIM})["fish.voice_id"], HIM)

    def test_a_new_turn_goes_back_to_the_settings_copy(self):
        speaker = tts.Speaker({}, None, spawn=lambda *a: None)
        speaker.use_voice({"persona": "diablo", "id": CALM, "speed": "0.98"})
        speaker.settle()
        self.assertEqual(speaker.voiced({"fish.voice_id": HER})["fish.voice_id"], HER)

    def test_the_stream_hands_the_voice_to_the_speaker(self):
        speaker = tts.Speaker({}, None, spawn=lambda *a: None)
        lines = [json.dumps(line) for line in (
            {"persona": "diablo", "voice": {"persona": "diablo", "id": HIM, "speed": "1.22"}},
            {"voice": {"persona": "diablo", "id": CALM, "speed": "0.98", "once": True}},
            {"say": "Right."},
            {"done": {"reply": "Right.", "voice": {"persona": "diablo", "id": CALM, "speed": "0.98", "once": True}}},
        )]
        said = []
        with mock.patch.dict(ears.SPEAKER, {"speaker": speaker}):
            found = ears.read_lines(lines, said.append)
        self.assertEqual((said, found["reply"]), (["Right."], "Right."))
        self.assertEqual(speaker.voiced({})["fish.voice_id"], CALM)
        self.assertEqual(speaker.voiced({})["fish.speed"], "0.98")


if __name__ == "__main__":
    unittest.main()
