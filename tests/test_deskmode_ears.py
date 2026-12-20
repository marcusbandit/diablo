"""The ears and the input field: what puts his words there, what keeps them in History, which replies get a card."""

from unittest import mock

import pytest

from test_live_words_ears import Hub, LiveCase
from voice import commands, deskmode, ears, livewords, presence, timeline


@pytest.fixture(autouse=True)
def no_sound(monkeypatch):
    monkeypatch.setattr(ears, "feedback", mock.Mock())


class TestField(LiveCase):
    def heard(self, live, test):
        for _ in range(200):
            if test((deskmode.read().get("line") or {}).get("text")):
                return True
            livewords.time.sleep(0.01)
        return False

    def speak(self, live, text, **more):
        live.feed(ears.np.zeros(1280, dtype="float32"))
        self.says(text, **more)

    def test_an_order_shows_as_he_says_it_and_is_corrected_whole(self):
        live = self.live(Hub())
        self.speak(live, "Open the sitting")
        self.assertTrue(self.heard(live, lambda t: t == "Open the sitting"))
        self.says("Open the settings page", revise=True)
        self.assertTrue(self.heard(live, lambda t: t == "Open the settings page"))
        self.assertEqual(deskmode.read()["line"]["id"], live.id)

    def test_a_plain_line_stays_out_of_it(self):
        hub = Hub()
        live = self.live(hub)
        self.speak(live, "What is for dinner")
        self.assertTrue(hub.until(lambda posts: posts))
        self.assertEqual(deskmode.read(), {})

    def test_a_practice_answer_never_shows_there(self):
        deskmode.touch()
        hub = Hub()
        live = self.live(hub, section="practice")
        self.speak(live, "開いて")
        self.assertTrue(hub.until(lambda posts: posts))
        self.assertIsNone(deskmode.read().get("line"))

    def test_speech_control_shows_lines_it_never_sends(self):
        deskmode.hold(True)
        hub = Hub()
        live = self.live(hub, shows=lambda words: False)
        self.speak(live, "scroll down")
        self.assertTrue(self.heard(live, lambda t: t == "scroll down"))
        self.assertEqual(hub.posts, [])

    def test_noise_clears_the_field(self):
        live = self.live(Hub())
        self.speak(live, "open it")
        self.assertTrue(self.heard(live, bool))
        live.drop(noise=True)
        self.assertIsNone(deskmode.read()["line"])

    def test_a_line_that_did_something_is_kept_though_no_screen_showed_it(self):
        hub = Hub()
        live = self.live(hub, shows=lambda words: False)
        live.keep = True
        live.drop("Scroll down.")
        self.assertTrue(hub.until(lambda posts: posts))
        self.assertEqual([(p["text"], p["over"]) for p in hub.posts], [("Scroll down.", True)])

    def test_stray_talk_in_speech_control_is_still_kept_nowhere(self):
        hub = Hub()
        self.live(hub, shows=lambda words: False).drop("Pass me the salt.")
        self.assertFalse(hub.until(lambda posts: posts, seconds=0.2))


def test_an_act_puts_the_field_up_and_keeps_the_line():
    tl = timeline.Timeline()
    tl.live, tl.info["text"] = mock.Mock(keep=False), "Milim, copy that"
    with mock.patch.object(commands, "run", return_value=(True, "")):
        ears.run_act({"action": "copy", "did": "copied"}, tl, {})
    assert deskmode.on() and deskmode.read()["persona"] == "milim"
    assert tl.live.keep is True


def test_a_locked_screen_puts_nothing_up(monkeypatch):
    monkeypatch.setattr(ears, "locked", lambda: True)
    ears.run_act({"action": "copy"}, timeline.Timeline(), {})
    assert not deskmode.on()


@pytest.mark.parametrize("mode, said, reply, card", [
    (True, "Open the mail", "Done, sir.", False),
    (True, "Open the mail", "I can't find it, sir.", True),
    (True, "What is this?", "Dark mode, sir.", True),
    (False, "Open the mail", "Done, sir.", True)])
def test_only_a_plain_done_in_the_mode_has_no_card(mode, said, reply, card):
    tl = timeline.Timeline()
    tl.info["text"] = said
    if mode:
        deskmode.touch()
    assert ears.on_card(tl, reply) is card


def test_a_reply_that_goes_on_gets_its_card_with_everything_so_far(monkeypatch):
    shown = []
    monkeypatch.setattr(presence, "show_reply", lambda words, **more: shown.append(words) or "c")
    deskmode.touch()
    tl = timeline.Timeline()
    tl.info["text"] = "Open the mail"
    assert list(ears.told(["Done, sir.", "But it is empty."], tl, False, True)) == ["Done, sir.", "But it is empty."]
    assert shown == ["Done, sir. But it is empty."]
