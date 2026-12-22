"""The fast paths of live computer control: fewer keys, no second look, his media key, and words that are not a search yet."""

import time
from unittest import mock

from voice import desktop, hands, liveaudit, shortcuts
from voice.modules.live import live, liveclauses


def test_a_key_combo_is_held_for_a_short_gap_not_a_quarter_second():
    sent = []
    with mock.patch.object(desktop, "_run", side_effect=lambda args, timeout=15: sent.append(args) or "ok"):
        assert desktop.press_key("ctrl+a") == "ok"
    assert sent == [["key", "-d", str(desktop.KEY_GAP_MS), "29:1", "30:1", "30:0", "29:0"]]
    assert desktop.KEY_GAP_MS <= 15


def _browser(page="watch"):
    return {"address": "0xa", "mapped": True, "class": "zen", "title": f"Example - YouTube {page}", "at": [0, 0], "size": [1920, 1080],
            "workspace": {"id": 1, "name": "1"}, "fullscreen": 0, "fullscreenClient": 0, "focusHistoryID": 0}


def test_a_new_tab_takes_its_address_in_its_own_bar_without_select_all():
    keys = []
    with mock.patch.object(hands, "_find_browser", return_value=_browser()), \
            mock.patch.object(hands.window, "bring", return_value=(True, "")), \
            mock.patch.object(hands, "press", side_effect=keys.append), \
            mock.patch.object(hands, "type_text", side_effect=lambda text: keys.append(f"type {text}")):
        assert hands.open_url_in_browser("https://example.com", new_tab=True) == (True, "")
        assert keys == ["ctrl+t", "ctrl+l", "type https://example.com", "Return"]
        keys.clear()
        assert hands.open_url_in_browser("https://example.com", new_tab=False) == (True, "")
        assert keys == ["ctrl+l", "type https://example.com", "Return"]


def test_a_search_uses_the_look_just_taken_and_types_over_the_selection():
    box = hands.Node(None, "entry", "field", "Search", [700, 20, 500, 40], [])
    seen = mock.Mock(controls=[box], client=_browser())
    keys, clicks = [], []
    with mock.patch.object(hands, "_find_browser", return_value=_browser()), \
            mock.patch.object(hands.window, "bring", return_value=(True, "")), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(hands, "Tree", side_effect=AssertionError("the window was just read")), \
            mock.patch.object(hands, "click_point", side_effect=lambda *a: clicks.append(a)), \
            mock.patch.object(hands, "press", side_effect=keys.append), \
            mock.patch.object(hands, "type_text", side_effect=lambda text: keys.append(f"type {text}")):
        assert hands.search_in_browser("example creator", tree=seen) == (True, "")
    assert clicks == [(950, 40)]
    assert keys == ["ctrl+a", "type example creator", "Return"]


def test_a_look_of_another_window_is_not_used_for_a_search():
    other = mock.Mock(controls=[], client={"address": "0xb"})
    walked = []

    def tree(client, monitors, seconds=0):
        walked.append(client["address"])
        return mock.Mock(controls=[], client=client)
    with mock.patch.object(hands, "_find_browser", return_value=_browser()), \
            mock.patch.object(hands.window, "bring", return_value=(True, "")), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(hands, "Tree", side_effect=tree), \
            mock.patch.object(hands, "ensure_page_focus"), \
            mock.patch.object(hands, "press"), mock.patch.object(hands, "type_text"):
        hands.search_in_browser("example", tree=other)
    assert walked == ["0xa"]


def _state(status, title="Example video one"):
    return {"url": "https://www.youtube.com/watch?v=one", "players": [{"player": "firefox", "status": status, "artist": "Example Creator",
                                                                        "title": title, "url": "https://www.youtube.com/watch?v=one"}]}


def test_pause_with_one_player_is_his_media_key_with_no_look_and_no_question():
    states = iter([_state("Playing"), _state("Paused")])
    keys = []
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: _browser() if a == ("activewindow",) else []), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=lambda: next(states)), \
            mock.patch.object(hands, "Tree", side_effect=AssertionError("no look needed")), \
            mock.patch.object(shortcuts, "jev_choose", side_effect=AssertionError("no question needed")), \
            mock.patch("voice.speakers.drop_pause"), \
            mock.patch.object(hands, "press", side_effect=keys.append):
        assert hands.media_action("pause") == (True, "paused via media key")
    assert keys == ["playpause"]


def test_with_two_players_pause_goes_to_the_page_by_its_own_key_chosen_by_code():
    two = {"url": "https://www.youtube.com/watch?v=one", "players": [
        {"player": "firefox", "status": "Playing", "artist": "", "title": "Example video one", "url": "https://www.youtube.com/watch?v=one"},
        {"player": "spotify", "status": "Paused", "artist": "", "title": "Example song", "url": ""}]}
    after = {**two, "players": [{**two["players"][0], "status": "Paused"}, two["players"][1]]}
    states = iter([two, after])
    keys = []
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: _browser() if a == ("activewindow",) else []), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=lambda: next(states)), \
            mock.patch.object(shortcuts, "jev_choose", side_effect=AssertionError("code knows YouTube's k")), \
            mock.patch.object(hands, "ensure_page_focus"), \
            mock.patch("voice.speakers.drop_pause"), \
            mock.patch.object(hands, "press", side_effect=keys.append):
        assert hands.media_action("pause", tree=mock.Mock(controls=[], client=_browser())) == (True, "paused via keyboard")
    assert keys == ["k"]


def test_known_first_picks_the_shortcut_without_asking():
    options = [{"method": "mouse"}, {"method": "keyboard"}]
    assert shortcuts.known_first("pause", options, {}) == "keyboard"
    assert shortcuts.known_first("pause", [{"method": "mouse"}], {}) == "mouse"


def test_a_clicked_video_that_plays_by_itself_is_never_toggled_back_to_paused():
    link = hands.Node(None, "link", "link", "Example video two by Example Creator 3 days ago 12:01", [300, 300, 600, 120], [])
    results = {"url": "https://www.youtube.com/results?search_query=example", "window_title": "example - YouTube", "players": []}
    playing = {"url": "https://www.youtube.com/watch?v=two", "window_title": "Example video two - YouTube",
               "players": [{"player": "firefox", "status": "Playing", "artist": "Example Creator", "title": "Example video two",
                            "url": "https://www.youtube.com/watch?v=two"}]}
    reads = iter([results, results, results, playing])
    keys = []
    with mock.patch.object(hands, "_find_browser", return_value=_browser("results")), \
            mock.patch.object(hands.window, "bring"), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=lambda: next(reads, playing)), \
            mock.patch.object(hands, "click_point"), \
            mock.patch.object(hands, "press", side_effect=keys.append):
        ok, why = hands.play_matching_video("Example Creator", tree=mock.Mock(controls=[link], client=_browser("results")))
    assert ok and "Example video two" in why
    assert "k" not in keys


def test_a_video_that_does_not_start_by_itself_is_started_once_with_k():
    link = hands.Node(None, "link", "link", "Example video two by Example Creator 3 days ago 12:01", [300, 300, 600, 120], [])
    results = {"url": "https://www.youtube.com/results?search_query=example", "players": []}
    paused = {"url": "https://www.youtube.com/watch?v=two", "players": [{"player": "firefox", "status": "Paused", "artist": "Example Creator",
                                                                         "title": "Example video two", "url": "https://www.youtube.com/watch?v=two"}]}
    started = {**paused, "players": [{**paused["players"][0], "status": "Playing"}]}
    keys = []
    box = {"state": results}

    def read():
        return box["state"]

    def click(*a):
        box["state"] = paused

    def press(key):
        keys.append(key)
        box["state"] = started
    with mock.patch.object(hands, "_find_browser", return_value=_browser("results")), \
            mock.patch.object(hands.window, "bring"), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(hands, "PLAYS_S", 0.05), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=read), \
            mock.patch.object(hands, "click_point", side_effect=click), \
            mock.patch.object(hands, "ensure_page_focus"), \
            mock.patch.object(hands, "press", side_effect=press):
        ok, _ = hands.play_matching_video("Example Creator", tree=mock.Mock(controls=[link], client=_browser("results")))
    assert ok and keys == ["k"]


def test_the_eye_hands_its_last_look_to_one_order_only_and_only_while_fresh():
    tree = mock.Mock(client={"address": "0xa", "title": "Example - YouTube"})
    with mock.patch.object(hands, "hypr", return_value={"address": "0xa", "title": "Example - YouTube"}):
        eye = _eye_with((tree, time.monotonic()))
        assert eye.fresh() is tree
        assert eye.fresh() is None
        assert _eye_with((tree, time.monotonic() - live.FRESH_S - 0.1)).fresh() is None


def test_a_search_is_not_cut_at_a_trailing_and_while_he_is_still_talking():
    got = liveclauses.extract("On YouTube, please search for ExampleCreator and...", over=False)
    assert got["do"] == "search" and got["query"] == "ExampleCreator"


def test_find_me_the_newest_version_is_not_a_search_yet():
    assert liveclauses.extract("Find me the newest version,", over=False) is None
    assert liveclauses.extract("Find me the newest version.", over=True) is None
    got = liveclauses.extract("Find me the newest version, the newest episode of Example Show.", over=True)
    assert got["query"] == "newest episode of Example Show"


def test_the_creator_of_a_search_leaves_out_newest_episode():
    assert liveclauses.subject("Example Show The Game newest episode") == "Example Show The Game"
    assert liveclauses.subject("the newest episode of Example Show") == "Example Show"
    assert liveclauses.subject("Lord of the Rings") == "Lord of the Rings"
    steps = liveclauses.extract_all("Find me the newest episode of Example Show and play it.", over=True)
    assert [s["do"] for s in steps] == ["search", "play_video"] and steps[1]["creator"] == "Example Show"


def test_opus_is_not_asked_while_he_only_chats_and_is_once_the_line_is_over():
    from tests.test_live import Talk

    talk = Talk("Display", "Sound").say("I think it is nice weather today")
    assert talk.mind.asked == []
    talk.say("I think it is nice weather today", over=True)
    assert talk.mind.words == "I think it is nice weather today"


def test_an_order_word_asks_opus_at_once():
    from tests.test_live import Talk

    talk = Talk("Display", "Sound").say("open the")
    assert talk.mind.words == "open the"


def test_a_name_on_screen_asks_opus_without_an_order_word():
    from tests.test_live import Talk

    talk = Talk("Display", "Sound").say("the sound")
    assert talk.mind.words == "the sound"


def test_words_read_by_the_letter_are_always_cued():
    assert live.cued(live.pieces("音を"))
    assert not live.cued(live.pieces("nice weather today"))
    assert live.cued(live.pieces("no the other"))


def test_a_press_leaves_the_pointer_where_it_clicked(monkeypatch):
    from voice import hands, reflex

    eye = live.Eye.__new__(live.Eye)
    target = reflex.Element("Sound", "button", "Sound", [10, 10, 80, 20], "atspi", node=object())
    clicked, moved = [], []

    class Hand:
        def act(self, screen, step, at):
            clicked.append(at.text)

    monkeypatch.setattr(hands, "locked", lambda: False)
    monkeypatch.setattr(hands, "cursor", lambda: (500, 500))
    monkeypatch.setattr(hands, "move", lambda *xy: moved.append(xy))
    monkeypatch.setattr(eye, "_aim", lambda *a: (Hand(), object(), target), raising=False)
    assert eye._press(target, None, lambda: True) == {"ok": True}
    assert clicked == ["Sound"] and moved == []


def test_a_live_session_does_not_start_when_its_own_lock_check_says_locked(monkeypatch):
    from voice import ears, hands

    for said, want in ((None, True), (True, True), (False, False)):
        monkeypatch.setitem(ears._SCREEN_LOCK, "at", float("-inf"))
        monkeypatch.setattr(hands, "locked", lambda said=said: said)
        monkeypatch.setattr(ears, "locked", lambda: False)
        assert ears.live_locked() is want


def test_the_lock_check_is_cached_for_a_second(monkeypatch):
    from voice import ears, hands

    calls = []
    monkeypatch.setitem(ears._SCREEN_LOCK, "at", float("-inf"))
    monkeypatch.setattr(hands, "locked", lambda: calls.append(1) or False)
    monkeypatch.setattr(ears, "locked", lambda: False)
    ears.live_locked()
    ears.live_locked()
    assert calls == [1]


def test_the_warm_judges_run_opus_for_every_side_call(monkeypatch, tmp_path):
    from hub import models

    seen = {}

    def popen(command, **kw):
        seen.update(kw["env"])
        raise OSError("no claude here")

    monkeypatch.setattr(live, "STATE_DIR", tmp_path)
    monkeypatch.setattr(live.subprocess, "Popen", popen)
    assert live.Warm(command=["claude"]).proc is None
    assert {k: seen.get(k) for k in models.ENV} == models.ENV


def test_a_title_of_common_words_is_still_a_search():
    got = liveclauses.extract_all("Search for The Last of Us and play it.", over=True)
    assert [c["do"] for c in got] == ["search", "play_video"] and got[0]["query"] == "Last of Us"


def test_a_query_that_begins_with_a_pronoun_keeps_it():
    assert liveclauses.extract("search for US election results", over=True)["query"] == "US election results"
    assert liveclauses.extract("search for Her soundtrack", over=True)["query"] == "Her soundtrack"


def test_names_made_of_descriptor_words_keep_them():
    for name in ("Top Gear", "Formula One", "One Direction", "New Order"):
        assert liveclauses.subject(name) == name
    assert liveclauses.subject("newest video from One Direction") == "One Direction"
    assert liveclauses.subject("Formula One newest episode") == "Formula One"


def _eye_with(seen, did_at=float("-inf")):
    eye = live.Eye.__new__(live.Eye)
    eye.seen, eye.did_at = seen, did_at
    return eye


def test_a_look_that_began_right_after_an_act_is_not_handed_on():
    tree = mock.Mock(client={"address": "0xa", "title": "Example - YouTube"})
    with mock.patch.object(hands, "hypr", return_value={"address": "0xa", "title": "Example - YouTube"}):
        now = time.monotonic()
        assert _eye_with((tree, now - 0.1), did_at=now - 0.3).fresh() is None
        assert _eye_with((tree, now - 0.1), did_at=now - 2.0).fresh() is tree


def test_a_look_of_a_page_whose_title_changed_is_not_handed_on():
    tree = mock.Mock(client={"address": "0xa", "title": "Example - YouTube"})
    with mock.patch.object(hands, "hypr", return_value={"address": "0xa", "title": "results - YouTube"}):
        assert _eye_with((tree, time.monotonic())).fresh() is None


def test_a_slow_media_key_is_waited_for_and_never_followed_by_a_second_toggle():
    reads = {"n": 0}

    def read():
        reads["n"] += 1
        return _state("Playing") if reads["n"] < 25 else _state("Paused")
    keys = []
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: _browser() if a == ("activewindow",) else []), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=read), \
            mock.patch("voice.speakers.drop_pause"), \
            mock.patch.object(hands, "press", side_effect=keys.append):
        assert hands.media_action("pause") == (True, "paused via media key")
    assert keys == ["playpause"]


def test_a_paused_video_is_started_with_k_while_music_plays_elsewhere():
    link = hands.Node(None, "link", "link", "Example video two by Example Creator 3 days ago 12:01", [300, 300, 600, 120], [])
    music = {"player": "spotify", "status": "Playing", "title": "Example song"}
    results = {"url": "https://www.youtube.com/results?search_query=example", "players": [music]}
    paused = {"url": "https://www.youtube.com/watch?v=two", "players": [music, {"player": "firefox", "status": "Paused",
                                                                                 "title": "Example video two"}]}
    started = {**paused, "players": [music, {**paused["players"][1], "status": "Playing"}]}
    keys, box = [], {"state": results}

    def click(*a):
        box["state"] = paused

    def press(key):
        keys.append(key)
        box["state"] = started
    with mock.patch.object(hands, "_find_browser", return_value=_browser("results")), \
            mock.patch.object(hands.window, "bring"), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(hands, "PLAYS_S", 0.05), \
            mock.patch.object(liveaudit, "read_end_state", side_effect=lambda: box["state"]), \
            mock.patch.object(hands, "click_point", side_effect=click), \
            mock.patch.object(hands, "ensure_page_focus"), \
            mock.patch.object(hands, "press", side_effect=press):
        ok, _ = hands.play_matching_video("Example Creator", tree=mock.Mock(controls=[link], client=_browser("results")))
    assert ok and keys == ["k"]
