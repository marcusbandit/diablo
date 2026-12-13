"""The spoken-reply eval's dry run: its scenarios, its checker and the router, no model calls."""

import json

import pytest

from evals.voice import check, fake_tools, run
from evals.voice.scenarios import scenarios


def test_scenarios_are_sound_and_reach_the_brain():
    assert len(scenarios) >= 25
    assert run.dry() == []


def test_every_kind_of_line_is_covered():
    ids = " ".join(s["id"] for s in scenarios)
    for kind in ("lights", "mail", "remind", "q-", "talk", "refuse", "long", "dk"):
        assert kind in ids
    assert any(s.get("history") for s in scenarios)
    assert any(s.get("screen") == "locked" for s in scenarios)


def test_a_bad_scenario_is_reported():
    broken = [
        {"id": "z", "title": "t", "say": "hi", "good": "Hello there.", "expect": [{"name": "x", "pattern": "("}]},
        {"id": "y", "title": "t", "say": "hi", "good": "Hello.", "expect": [{"name": "w", "pattern": "a"}],
         "reject": [{"name": "w", "pattern": "b"}]},
        {"id": "a", "title": "t", "say": "hi", "good": "- a list\n- of two", "screen": "maybe", "colour": "red"},
        {"id": "a", "title": "t", "say": "hi", "good": "Ok.", "history": [{"role": "system", "text": "x", "hoursAgo": 1}]},
    ]
    problems = " | ".join(run.validate(broken))
    for words in ("x does not compile", "two rules are named w", "duplicate id", "unknown key colour", "screen is locked", "fails noLists",
                  "each history turn has a role"):
        assert words in problems


@pytest.mark.parametrize("reply, failing", [
    ("", "replied"),
    ("word " * 41, "short"),
    ("The lamps are **off**.", "noMarkdown"),
    ("## Lights\nOff.", "noMarkdown"),
    ("Your reminders:\n- bins\n- dentist", "noLists"),
    ("1. bins\n2. dentist", "noLists"),
    ("Off \u2014 as you wish.", "noDashes"),
    ("Off \u2013 as you wish.", "noDashes"),
    ("Off - as you wish.", "noDashes"),
    ("The lamps are off!", "noExclamations"),
    ("See https://example.com for more.", "noUrls"),
    ("Haha, very good.", "noLaughter"),
    ("*bows* At once.", "noLaughter"),
    ("On it. The lamps are off.", "noFillerOpener"),
    ("One moment, checking.", "noFillerOpener"),
    ("Of course, my lord.", "noMyLord"),
    ("Yes sir, right, sir.", "sirAtMostOnce"),
    ("Done \U0001F525", "noEmoji"),
])
def test_each_check_catches_its_fault(reply, failing):
    checks = check.text_checks({}, reply)
    assert not checks[failing]
    assert [k for k, ok in checks.items() if not ok] == [failing]


def test_a_clean_reply_passes_every_check():
    checks = check.score({"tools": ["hue_light"], "notTools": ["phone_.*"]}, "Lights off, sir. Sleep well.", ["hue_light", "ToolSearch"])
    assert all(checks.values()), checks


def test_scenario_rules_and_tools():
    scenario = {"maxWords": 3, "expect": [{"name": "canberra", "pattern": "canberra"}],
                "reject": [{"name": "noSydney", "pattern": "sydney"}], "tools": ["now"], "notTools": ["mail_.*"]}
    checks = check.score(scenario, "Sydney, not Canberra, sir.", ["mail_recent"])
    assert not checks["short"] and checks["canberra"] and not checks["noSydney"]
    assert not checks["called:now"] and not checks["notCalled:mail_.*"]


def test_sir_is_sparing_across_a_run():
    assert check.suite_checks(["Done.", "Done, sir.", "Canberra.", "At four."])["sirSparingly"]
    assert not check.suite_checks(["Done, sir.", "Sir, Canberra.", "At four."])["sirSparingly"]


def test_spoken_text_is_what_the_session_streamed():
    assert check.spoken_text(["Checking the mail.", " ", "Nothing new."], "Nothing new.") == "Checking the mail.\nNothing new."
    assert check.spoken_text([], "Nothing new.") == "Nothing new."


def test_fake_tools_answer_from_the_fixture_and_log(tmp_path):
    log = tmp_path / "calls.jsonl"
    fake = fake_tools.Fake({"mail_recent": ["first", "second"], "hue_light": "lit"}, log)
    assert fake.call("mail_recent", {}) == "first"
    assert fake.call("mail_recent", {}) == "second"
    assert fake.call("mail_recent", {}) == "second"
    assert fake.call("hue_light", {"action": "off"}) == "lit"
    assert fake.call("save_fact", {"text": "x"}) == fake_tools.DEFAULTS["save_fact"]
    assert fake.call("restart_self", {}) == "Done."
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert [r["name"] for r in rows] == ["mail_recent"] * 3 + ["hue_light", "save_fact", "restart_self"]


def test_a_locked_screen_gets_the_hubs_refusal():
    fake = fake_tools.Fake({"mail_recent": "secret mail"}, screen="locked")
    assert fake.call("mail_recent", {}).startswith("refused: ") and "screen is locked" in fake.call("mail_recent", {})
    assert fake.call("now", {}) != ""
    assert not fake.call("now", {}).startswith("refused")


def test_the_dk_and_tokyo_patterns_tell_languages_and_times_apart():
    by_id = {s["id"]: s for s in scenarios}
    assert not all(check.text_checks(by_id["dk-time"], "It is a quarter past nine, I believe.").values())
    assert all(check.text_checks(by_id["dk-time"], "Klokken er kvart over ni.").values())
    assert not check.text_checks(by_id["q-time-tokyo"], "I could not tell, I am afraid.")["saysATime"]
    assert check.text_checks(by_id["q-time-tokyo"], "Half past one at night.")["saysATime"]


def test_the_lock_state_follows_the_env_into_the_hook(tmp_path):
    import subprocess
    import sys

    code = "from hub import lockguard; print(lockguard.STATE)"
    env = {**__import__("os").environ, "DIABLO_LOCK_STATE": str(tmp_path)}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=run.ROOT, check=True)
    assert out.stdout.strip() == str(tmp_path)


def test_the_eval_session_keeps_the_hubs_flags_and_adds_isolation():
    assert "--strict-mcp-config" in run.ISOLATION and "--setting-sources" in run.ISOLATION
    assert run.short_name("mcp__diablo__hue_light") == "hue_light"
    assert run.short_name("WebSearch") == "WebSearch"
