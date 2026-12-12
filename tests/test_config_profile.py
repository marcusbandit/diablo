import hashlib
import os
import subprocess
import sys
from pathlib import Path

from hub import charter, fleet, hue, owner, peers

ROOT = Path(__file__).resolve().parent.parent
FLEET = "box-standby standby t3; box-desktop desktop t3 wake=00:00:5e:00:53:01; box-hub hub t3; box-laptop laptop t3"
PROFILE = {
    "DIABLO_LOCAL_ENV": "/nonexistent/diablo-local.env",
    "DIABLO_OWNER_NAME": "Robin",
    "DIABLO_OWNER_FULL_NAME": "Robin Example",
    "DIABLO_OWNER_TITLE": "boss",
    "DIABLO_TIMEZONE": "America/Toronto",
    "DIABLO_CURRENCY": "CAD",
    "DIABLO_FLEET": FLEET,
    "DIABLO_PEER_AGENTS": "agent@example.com=Example Agent=Alex Example",
}


def test_fleet_reads_roles_t3_and_wake():
    found = fleet.parse("box-a hub desktop t3 wake=00:00:5e:00:53:02; box-b; box-b standby; box-c laptop gpu")
    assert [box.host for box in found] == ["box-a", "box-b", "box-c"]
    assert found[0].roles == ("hub", "desktop") and found[0].t3 and found[0].mac == "00:00:5e:00:53:02"
    assert found[1].roles == ("other",) and not found[1].t3
    assert found[2].roles == ("laptop",)


def test_fleet_asks_by_role(monkeypatch):
    monkeypatch.setenv("DIABLO_FLEET", FLEET)
    assert fleet.by_role("desktop") == "box-desktop"
    assert fleet.by_role("build") == ""
    assert fleet.t3_hosts() == ["box-standby", "box-desktop", "box-hub", "box-laptop"]
    assert fleet.work_host() == "box-standby"
    assert fleet.main_hub() == "box-hub"
    assert fleet.mac("box-desktop") == "00:00:5e:00:53:01"


def test_fleet_falls_back_to_the_older_keys(monkeypatch):
    monkeypatch.delenv("DIABLO_FLEET", raising=False)
    monkeypatch.setenv("DIABLO_DESKTOP_HOST", "old-desk")
    monkeypatch.setenv("DIABLO_WOL_MAC", "00:00:5e:00:53:03")
    monkeypatch.setenv("DIABLO_LAPTOPS", "old-lap")
    monkeypatch.setenv("DIABLO_FLEET_EXTRA", "old-extra")
    assert fleet.hosts() == ["old-desk", "old-lap", "old-extra"]
    assert fleet.by_role("desktop") == "old-desk" and fleet.mac("old-desk") == "00:00:5e:00:53:03"


def test_an_empty_fleet_names_no_box(monkeypatch):
    for key in ("DIABLO_FLEET", "DIABLO_DESKTOP_HOST", "DIABLO_LAPTOPS", "DIABLO_FLEET_EXTRA"):
        monkeypatch.delenv(key, raising=False)
    assert fleet.hosts() == [] and fleet.by_role("desktop") == "" and fleet.work_host() == ""
    assert fleet.main_hub() == "the main hub"
    assert "set DIABLO_FLEET" in fleet.fleet_run("box-x", "true")


def test_owner_without_a_name_stays_readable(monkeypatch):
    monkeypatch.delenv("DIABLO_OWNER_NAME", raising=False)
    monkeypatch.delenv("DIABLO_OWNER_FULL_NAME", raising=False)
    assert owner.called() == "your owner" and owner.cap() == "Your owner" and owner.card() == "You"
    assert owner.alt() == "" and owner.full_name() == "your owner" and owner.mail_name() == ""
    assert owner.fill("Serve {owner}. {Owner} decides.") == "Serve your owner. Your owner decides."


def test_owner_profile_fills_tokens(monkeypatch):
    for key, value in PROFILE.items():
        monkeypatch.setenv(key, value)
    assert owner.fill("{owner} {owner_full} {Title} {money} {city}") == "Robin Robin Example Boss dollars Toronto"
    assert owner.zone().key == "America/Toronto"
    monkeypatch.setenv("DIABLO_TIMEZONE", "Nowhere/Never")
    assert owner.zone_name() == owner.DEFAULT_ZONE


def test_peers_come_from_config(monkeypatch):
    monkeypatch.setenv("DIABLO_PEER_AGENTS", "Agent@Example.com=Example Agent=Alex Example; other@example.com")
    assert peers.addresses() == "agent@example.com,other@example.com"
    assert peers.names() == "agent@example.com=Example Agent"
    assert peers.section_id() == "example-agent" and peers.title() == "Example Agent"
    assert peers.person_of("agent@example.com") == "Alex Example"
    assert peers.tags() == ("[Agent]", "[For Alex Example]")
    text = peers.protocol("agent@example.com")
    assert "Example Agent (Alex Example's agent)" in text and "{" not in text


def test_no_peers_means_a_generic_panel(monkeypatch):
    monkeypatch.delenv("DIABLO_PEER_AGENTS", raising=False)
    monkeypatch.delenv("DIABLO_MAIL_AGENT", raising=False)
    assert peers.peers() == [] and peers.section_id() == "agents" and peers.title() == "Agents"
    assert peers.tags() == ("[Agent]",)


def test_hue_names_parse_display_names_and_nicknames(monkeypatch):
    monkeypatch.setenv("DIABLO_HUE_NAMES", "left=desk lamp,desk; up=ceiling light")
    words = hue.lamp_words()
    assert words == {"left": ["desk lamp", "desk"], "up": ["ceiling light"]}


def test_hue_names_default_to_the_three_lamps():
    assert hue.NAMES == {"left": "corner lamp", "up": "ceiling panel", "right": "wood lamp"}
    assert hue.TARGETS["ceiling panel"] == "up" and hue.TARGETS["surimu"] == "up"


def test_the_charter_renders_from_config_with_no_tokens_left(monkeypatch):
    for key, value in PROFILE.items():
        monkeypatch.setenv(key, value)
    text = charter.render(charter.OPENING + "\n\n" + charter.BODY)
    assert "serving Robin" in text and "t3-box-standby" in text and "box-desktop" in text
    assert "{owner}" not in text and "{desktop}" not in text and "{t3_boxes}" not in text


def _render(env):
    code = "import hashlib; from hub import charter; print(hashlib.sha256((charter.charter() + charter.charter('milim')).encode()).hexdigest())"
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_the_charter_is_byte_identical_across_restarts():
    env = {**os.environ, **PROFILE, "DIABLO_PERSONA_MD": str(ROOT / "PERSONA.md")}
    first, second = _render(env), _render(env)
    assert first == second and first != hashlib.sha256(b"").hexdigest()
    assert _render({**env, "DIABLO_OWNER_NAME": "Sam"}) != first


def test_waking_the_desktop_follows_the_fleet(monkeypatch):
    from hub import boot, settings

    monkeypatch.setattr(settings, "get", lambda key: None)
    monkeypatch.setenv("DIABLO_FLEET", "box-hub hub; box-desktop desktop t3 wake=00:00:5e:00:53:04")
    monkeypatch.delenv("DIABLO_DESKTOP_HOST", raising=False)
    monkeypatch.delenv("DIABLO_WOL_MAC", raising=False)
    assert (boot.host(), boot.mac()) == ("box-desktop", "00:00:5e:00:53:04")
    monkeypatch.setenv("DIABLO_FLEET", "box-hub hub; box-laptop laptop t3")
    assert ",".join(fleet.with_role("laptop")) == "box-laptop"


def test_the_older_keys_still_give_t3_boxes_and_paired_ones_count(monkeypatch, tmp_path):
    from hub import settings, t3link

    monkeypatch.delenv("DIABLO_FLEET", raising=False)
    monkeypatch.setenv("DIABLO_DESKTOP_HOST", "old-desk")
    assert fleet.t3_hosts() == ["old-desk"]
    monkeypatch.delenv("DIABLO_DESKTOP_HOST")
    monkeypatch.setattr(settings, "get", lambda key: None)
    store = tmp_path / "t3.json"
    store.write_text('{"box-a": {"url": "https://box-a.example.ts.net"}, "box-b": {}}')
    monkeypatch.setenv("DIABLO_T3_TOKENS", str(store))
    assert t3link.environments() == ["box-a", "box-b"]


def test_empty_languages_fall_back_to_the_default(monkeypatch):
    monkeypatch.setenv("DIABLO_OWNER_LANGUAGES", " , ")
    assert owner.languages() == "English, Japanese and Danish" and owner.first_language() == "English"


def test_the_owners_taste_keeps_one_key_and_adopts_rows_under_his_name(monkeypatch, tmp_path):
    from hub import db
    from hub.modules import taste

    db.init(str(tmp_path / "diablo.db"))
    db.put_taste({"person": "Robin", "person_key": "robin", "category": "food", "item": "Olives", "item_key": "olives",
                  "context": "", "context_key": "", "stance": "hate", "note": "", "certainty": "high", "source": "said",
                  "aspiration": "", "created": 1, "updated": 1})
    entry, _ = taste.add({"item": "sushi", "stance": "love"}, now=2)[0]
    assert entry["person_key"] == taste.OWNER_KEY
    rows = taste.entries(taste.OWNER, "food")
    assert [(row["item"], row["person_key"], row["person"]) for row in rows] == [
        ("Sushi", "owner", taste.OWNER), ("Olives", "owner", taste.OWNER)]


def test_mail_sorted_under_the_old_labels_gets_the_new_ones(monkeypatch, tmp_path):
    import sqlite3

    from hub import mailbox

    path = tmp_path / "mail.db"
    monkeypatch.setenv("DIABLO_MAIL_DB", str(path))
    mailbox.reset_for_tests()
    mailbox.conn()
    mailbox.write("INSERT INTO mails (account, uid, sender, subject, category, kind, received) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  ("gmail", 1, "agent@example.com", "hi", "old-peer-label", "for_someone", 1.0))
    mailbox.reset_for_tests()
    mailbox.conn()
    row = sqlite3.connect(path).execute("SELECT category, kind FROM mails").fetchone()
    mailbox.reset_for_tests()
    assert row == ("peer", "for_owner")


def _fresh(code, env):
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return done.stdout


def test_a_thread_asks_with_one_marker_and_the_name_still_counts():
    code = ("from hub import t3settle as t; print(t.MESSAGES['ship']); "
            "print(t.NEEDS.findall('Done.\\n\\n**NEEDS ROBIN: Ship it?**\\nNEEDS OWNER: Or not?\\nNEEDS WORK: no'))")
    named = _fresh(code, {**os.environ, **PROFILE})
    assert "NEEDS OWNER: <one short" in named and "Robin was asked whether to merge {prs}" in named
    assert "['Ship it?', 'Or not?']" in named and "{owner}" not in named.lower()
    unnamed = _fresh(code, {**os.environ, **PROFILE, "DIABLO_OWNER_NAME": ""})
    assert "NEEDS OWNER: <one short" in unnamed and "Your owner was asked" in unnamed and "['Or not?']" in unnamed


def test_the_hub_runs_on_the_owners_clock():
    code = ("import datetime as dt; from hub import owner; owner.apply_zone(); "
            "print(dt.datetime.fromtimestamp(1765580400).strftime('%d %H:%M'))")
    env = {**os.environ, **PROFILE, "TZ": "UTC"}
    assert _fresh(code, env).strip() == "12 18:00"
    assert _fresh(code, {**env, "DIABLO_TIMEZONE": ""}).strip() == "12 23:00"


def test_a_reminder_goes_to_the_service_with_his_offset(monkeypatch):
    from hub.modules import reminders

    assert reminders._due("2026-11-20T13:00") == "2026-11-20T13:00"
    monkeypatch.setenv("DIABLO_TIMEZONE", "America/Toronto")
    assert reminders._due("2026-11-20T13:00") == "2026-11-20T13:00-05:00"
    assert reminders._due("2026-11-20T13:00+01:00") == "2026-11-20T13:00+01:00"
    assert [reminders._due(text) for text in ("+20m", "2026-11-20", "")] == ["+20m", "2026-11-20", ""]
    assert reminders._due("13:00").endswith(("T13:00-05:00", "T13:00-04:00"))


def test_a_lamp_with_no_configured_name_still_counts(monkeypatch):
    from unittest import mock

    monkeypatch.setattr(hue, "NAMES", {"left": "desk lamp"})
    monkeypatch.setattr(hue, "TARGETS", {"left": "left", "desk lamp": "left"})
    lamps = {"left": "1", "up": "2"}
    assert hue._chosen(lamps, "up") == ([("up", "2")], None)
    assert hue._chosen(lamps, "attic") == (None, "unknown light attic; known: desk lamp, up")
    monkeypatch.setattr(hue, "_bridge", lambda: ("192.0.2.5", "key", lamps))
    reply = mock.Mock(json=lambda: {"1": {"state": {"on": True}}, "2": {"state": {"on": False}}})
    monkeypatch.setattr(hue.httpx, "get", lambda *a, **k: reply)
    assert [(lamp["id"], lamp["name"]) for lamp in hue.lamp_states()] == [("left", "desk lamp"), ("up", "up")]


def test_a_title_with_marks_is_still_filler():
    code = ("from hub import answers, duereminders; print(answers._STOP.match(answers.plain('stop, mr. example')) is not None, "
            "{'mr', 'example'} <= duereminders.DONE_FILL)")
    assert _fresh(code, {**os.environ, **PROFILE, "DIABLO_OWNER_TITLE": "Mr. Example"}).strip() == "True True"


def test_spoken_prompts_and_replies_carry_the_configured_name_and_title():
    code = ("from hub import answers, duereminders, intro, practice, talk; "
            "print(intro.RULES, intro.SIR, intro.VOICES, practice.JUDGE, talk.ORIGIN, talk.NOTE, duereminders.LINES['done'], duereminders.ZONE.key); "
            "print('tail:' + answers._TAIL.sub('', 'weather boss'))")
    said = _fresh(code, {**os.environ, **PROFILE})
    assert "the moment Robin stops speaking" in said and "address him as boss" in said and "Boss and my lord" in said
    assert "practice for Robin, a beginner" in said and "not from Robin" in said and "Robin hears none of it" in said
    assert "Very good, boss. Marked done." in said and "America/Toronto" in said and "tail:weather\n" in said
