import io
import json
import math
import os
import re
import stat
import struct
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deploy.setup import envexample, steps, wizard  # noqa: E402
from deploy.setup.context import Paths, parse_fleet, render_fleet  # noqa: E402
from deploy.setup.envfile import EnvFile, quote  # noqa: E402
from deploy.setup.state import DONE, SKIPPED, State  # noqa: E402
from deploy.setup.strings import TEXT  # noqa: E402
from deploy.setup.system import DryRun, Ran, Reply, System  # noqa: E402
from deploy.setup.tomlfile import TomlError, TomlFile  # noqa: E402
from deploy.setup.ui import Console  # noqa: E402

BOT_TOKEN = "123456:TEST-bot-token-not-real"
TTS_KEY = "cartesia-test-key-not-real"
STT_KEY = "stt-test-key-not-real"
API_KEY = "sk-test-api-key-not-real"

SAMPLE = """# ~/.config/diablo/local.env: the values that belong to this box.
# Read by the hub.

# Where the hubs answer. Defaults are names.
DIABLO_HUB_URL=http://100.64.0.1:8755
DIABLO_STANDBY_URL=http://100.64.0.2:8755

# Food delivery: where it goes, as lat,lon.
# Left out, the phone's location is used.
#DIABLO_DELIVERY_AT=55.0000,12.0000

# hub

# The owner's first name, as he calls you.
DIABLO_OWNER_NAME=Alex
# The owner's time zone.
#DIABLO_TIMEZONE=America/Chicago

# == desktop and devices ==
# the checkout the desktop units run from
#DIABLO_REPO_DIR=/srv/diablo
#DIABLO_STT_BIND=100.64.0.3
#DIABLO_BOT_TOKEN=
"""


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_example_parser_reads_sections_comments_and_examples():
    sections = envexample.parse(SAMPLE)
    assert [section.name for section in sections] == ["general", "hub", "desktop and devices"]
    entries = envexample.entries(sections)
    assert entries["DIABLO_HUB_URL"].active and entries["DIABLO_HUB_URL"].example == "http://100.64.0.1:8755"
    assert entries["DIABLO_STANDBY_URL"].comment == entries["DIABLO_HUB_URL"].comment
    assert entries["DIABLO_HUB_URL"].label == "Where the hubs answer."
    assert not entries["DIABLO_DELIVERY_AT"].active
    assert entries["DIABLO_DELIVERY_AT"].comment.endswith("the phone's location is used.")
    assert entries["DIABLO_OWNER_NAME"].section == "hub"
    assert entries["DIABLO_OWNER_NAME"].label == "The owner's first name, as he calls you."
    assert entries["DIABLO_TIMEZONE"].label == "The owner's time zone."
    assert entries["DIABLO_REPO_DIR"].section == "desktop and devices"
    assert entries["DIABLO_REPO_DIR"].label == "the checkout the desktop units run from"
    assert entries["DIABLO_STT_BIND"].label == entries["DIABLO_REPO_DIR"].label
    assert entries["DIABLO_BOT_TOKEN"].secret and not entries["DIABLO_HUB_URL"].secret


def test_example_parser_sections_need_a_line_of_their_own():
    text = "# hub\n# Where it listens.\nDIABLO_A_B=1\n\n# Hub\n\nDIABLO_C_D=2\n\n# not a section\nDIABLO_E_F=3\n"
    sections = envexample.parse(text)
    names = {entry.key: entry.section for section in sections for entry in section.entries}
    assert names == {"DIABLO_A_B": "hub", "DIABLO_C_D": "Hub", "DIABLO_E_F": "Hub"}
    entries = envexample.entries(sections)
    assert entries["DIABLO_A_B"].comment == "Where it listens."
    assert entries["DIABLO_E_F"].comment == "not a section"


def test_the_real_example_parses_into_prompts():
    sections = envexample.load(ROOT / "deploy" / "local.env.example")
    entries = envexample.entries(sections)
    assert {"DIABLO_HUB_URL", "DIABLO_STANDBY_URL", "DIABLO_HUB_BIND"} <= set(entries)
    assert entries["DIABLO_HUB_URL"].active
    assert all(entry.label and entry.label != entry.key for entry in entries.values())
    assert entries["DIABLO_STANDBY_URL"].comment and entries["DIABLO_HUB_URL"].comment


def test_env_file_keeps_unknown_keys_and_comments_and_is_private(tmp_path):
    path = tmp_path / "local.env"
    path.write_text("# mine\nOTHER_KEY=keep me\nDIABLO_HUB_URL=http://100.64.0.9:8755\n\nexport LEGACY_X=1\n")
    os.chmod(path, 0o644)
    env = EnvFile(path)
    env.set("DIABLO_HUB_URL", "http://100.64.0.1:8755")
    env.set("DIABLO_FLEET", "boxa hub desktop t3; boxb standby")
    assert env.save() == ["DIABLO_HUB_URL", "DIABLO_FLEET"]
    text = path.read_text()
    assert text.splitlines()[:2] == ["# mine", "OTHER_KEY=keep me"]
    assert "export LEGACY_X=1" in text
    assert "DIABLO_HUB_URL=http://100.64.0.1:8755" in text and "100.64.0.9" not in text
    assert mode(path) == 0o600
    again = EnvFile(path)
    assert again.get("DIABLO_FLEET") == "boxa hub desktop t3; boxb standby"
    assert again.get("OTHER_KEY") == "keep me"
    assert again.save() == []
    assert path.read_text() == text


@pytest.mark.parametrize("value", [
    "plain", "two words", "a;b c", "it's quoted", "say \"hi\" for $5 `now`", "x=y,z=w", "",
    "it's \"both\" for $5 \\ `now`",
])
def test_env_values_read_back_the_same_in_python_bash_and_the_hub(tmp_path, value):
    from hub import localenv

    path = tmp_path / "local.env"
    env = EnvFile(path)
    env.set("DIABLO_X", value)
    env.save()
    assert EnvFile(path).get("DIABLO_X") == value
    if "\\" not in quote(value):
        assert localenv.parse(path.read_text())["DIABLO_X"] == value
    shell = subprocess.run(["bash", "-c", 'set -a; . "$1"; printf %s "$DIABLO_X"', "-", str(path)],
                           capture_output=True, text=True, check=True)
    assert shell.stdout == value


def test_env_file_refuses_multiline_values(tmp_path):
    with pytest.raises(ValueError):
        EnvFile(tmp_path / "local.env").set("DIABLO_X", "one\ntwo")


def test_toml_file_updates_keys_in_place_and_keeps_the_rest(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('hub_token = "CHANGE_ME"\nmystery = 3\n\n[door]\nproxies = []\nowners = ["a"]\n')
    config = TomlFile(path)
    config.set("hub_token", "fresh")
    config.set("hub_url", "http://100.64.0.1:8755")
    config.set("owners", ["a", "b"], table="door")
    config.set("primary", "http://100.64.0.1:8755", table="standby")
    config.save()
    import tomllib

    data = tomllib.loads(path.read_text())
    assert data["hub_token"] == "fresh" and data["mystery"] == 3
    assert data["hub_url"] == "http://100.64.0.1:8755"
    assert data["door"] == {"proxies": [], "owners": ["a", "b"]}
    assert data["standby"] == {"primary": "http://100.64.0.1:8755"}
    assert path.read_text().index("hub_url") < path.read_text().index("[door]")
    assert mode(path) == 0o600


def test_toml_file_refuses_to_rewrite_a_multiline_value(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('names = [\n  "a",\n]\n')
    with pytest.raises(TomlError):
        TomlFile(path).set("names", ["b"])
    path.write_text("broken = \n")
    with pytest.raises(TomlError):
        TomlFile(path)


def test_fleet_round_trip():
    text = "boxa hub desktop t3 wake=00:00:5e:00:53:01; boxb standby"
    boxes = parse_fleet(text)
    assert boxes[0] == {"alias": "boxa", "roles": ["hub", "desktop"], "t3": True, "wake": "00:00:5e:00:53:01"}
    assert render_fleet(boxes) == text


def test_console_never_writes_a_secret_back():
    out = io.StringIO()
    ui = Console(out=out, inp=io.StringIO(""), answers={"key": API_KEY})
    assert ui.ask("key", "API key", secret=True) == API_KEY
    assert ui.ask("again", "API key", default=API_KEY, secret=True) == API_KEY
    assert API_KEY not in out.getvalue()
    assert "(hidden)" in out.getvalue()


def test_console_reads_scripted_stdin_line_by_line():
    out = io.StringIO()
    ui = Console(out=out, inp=io.StringIO("Alex\n\nn\n2\n"))
    assert ui.ask("a", "Name") == "Alex"
    assert ui.ask("b", "Zone", default="UTC") == "UTC"
    assert ui.confirm("c", "Go?", True) is False
    assert ui.choose("d", "Pick", [("x", "X"), ("y", "Y")], default="x") == "y"
    assert ui.confirm("e", "More?", True) is True


def test_state_remembers_each_step(tmp_path):
    state = State(tmp_path / "s.json")
    assert state.first_run and state.status("hub") is None
    state.mark("hub", SKIPPED)
    state.roles = ["hub"]
    again = State(tmp_path / "s.json")
    assert again.status("hub") == SKIPPED and again.roles == ["hub"]
    again.mark("hub", DONE, "fine")
    again.finish()
    last = State(tmp_path / "s.json")
    assert last.status("hub") == DONE and last.note("hub") == "fine" and not last.first_run
    assert mode(tmp_path / "s.json") == 0o600


def loud_pcm(seconds=1):
    frames = [int(20000 * math.sin(2 * math.pi * 440 * n / 16000)) for n in range(16000 * seconds)]
    return struct.pack(f"<{len(frames)}h", *frames)


class FakeSystem(System):
    def __init__(self, tools=("uv", "rsync", "tailscale", "pactl", "pw-record", "claude", "git"), replies=None):
        super().__init__()
        self.tools = set(tools)
        self.calls = []
        self.requests = []
        self.replies = replies or {}

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.tools else None

    def run(self, argv, *, input=None, timeout=900, env=None, cwd=None, interactive=False):
        argv = [str(part) for part in argv]
        self.calls.append(argv)
        line = " ".join(argv)
        outputs = {
            "tailscale ip -4": "100.64.0.1\n",
            "tailscale status --json": json.dumps({"MagicDNSSuffix": "example.ts.net."}),
            "ip -4 route show default": "default via 192.0.2.1 dev eth0 proto dhcp\n",
            "ip -4 route show scope link dev eth0": "192.0.2.0/24 proto kernel scope link src 192.0.2.10\n",
            "claude auth status": json.dumps({"loggedIn": True}),
            "pactl get-default-source": "alsa_input.example-mic\n",
            "systemctl --user is-active": "active\n",
            "git -C": "abc1234\n",
        }
        for start, out in outputs.items():
            if line.startswith(start):
                return Ran(0, out)
        if argv[0] == "rsync" and not Path(argv[-1]).parent.is_dir():
            return Ran(11, "", f"mkdir {argv[-1]} failed: No such file or directory")
        if argv[0] == "tar":
            (Path(argv[argv.index("-C") + 1]) / "piper").write_text("")
        return Ran(0)

    def download(self, url, target, timeout=600):
        self.calls.append(["download", url])
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_text("")
        return True

    def http(self, method, url, *, headers=None, body=None, timeout=10):
        self.requests.append((method, url, headers or {}, body))
        for (want_method, suffix), reply in self.replies.items():
            if method == want_method and url.endswith(suffix):
                return reply
        if self.replies and method == "PUT" and "/v1/settings/" in url:
            return Reply(200, {"ok": True})
        return Reply(None, None, "no route in the test")

    def sleep(self, seconds):
        return None

    def hostname(self):
        return "boxa"

    def user(self):
        return "alex"

    def timezone(self):
        return "America/Chicago"

    def language(self):
        return "en-US"

    def graphical(self):
        return True

    def cameras(self):
        return []

    def record(self, seconds):
        return loud_pcm()

    def hue_discover(self):
        return ["192.0.2.20"]

    def hue_pair(self, host):
        return "hue-key-not-real", ""

    def lan_ip(self):
        return "192.0.2.10"


HUB_REPLIES = {
    ("GET", "/v1/health"): Reply(200, {"ok": True, "role": "hub"}),
    ("POST", "/v1/chat"): Reply(200, {"reply": "Good evening. I am Diablo, at your service."}),
    ("GET", "/app/"): Reply(200, "<html></html>"),
    ("POST", "/v1/pair/code"): Reply(200, {"code": "ABCD-EFGH", "url": "http://100.64.0.1:8755/app/pair.html?code=ABCDEFGH",
                                           "link": "diablo://pair?host=x&code=ABCDEFGH"}),
    ("GET", "/getMe"): Reply(200, {"ok": True, "result": {"username": "example_bot"}}),
    ("POST", "/v1/restart"): Reply(200, {"ok": True}),
}


@pytest.fixture
def no_real_world(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"the wizard reached the real machine: {args[:1]}")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "call", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def checkout(folder, built):
    """This checkout under another path, with or without a built web app, whichever this one has."""
    (folder / "web").mkdir(parents=True)
    for each in ROOT.iterdir():
        if each.name not in ("web", ".git"):
            (folder / each.name).symlink_to(each)
    if built:
        (folder / "web/dist").mkdir()
        (folder / "web/dist/index.html").write_text("<title>Diablo</title>")
    return folder


def run_wizard(home, argv, answers, system, stdin="", repo=ROOT):
    out = io.StringIO()
    console = Console(out=out, inp=io.StringIO(stdin), answers=answers, color=False)
    code = wizard.main(argv, system=system, console=console, paths=Paths(home, repo))
    return code, out.getvalue()


FULL = {
    "welcome.roles": "hub,desktop",
    "welcome.name": "Alex",
    "network.alias": "boxa",
    "network.standby": "boxb",
    "env.DIABLO_WOL_MAC": "00:00:5e:00:53:01",
    "brain.kind": "claude",
    "talk.stt_key": STT_KEY,
    "talk.telegram": True,
    "talk.bot_token": BOT_TOKEN,
    "voice.train.diablo": False,
    "voice.train.milim": False,
    "voice.tts": "cartesia",
    "voice.tts_key": TTS_KEY,
    "voice.tts_voice": "voice-id-example",
    "phone.go": False,
    "orb.go": False,
    "hue.go": True,
    "mail.go": False,
    "reminders.go": False,
    "camera.go": False,
    "t3.go": True,
    "t3.boxa": True,
    "t3.boxb": False,
    "standby.go": False,
    "values.go": True,
}


@pytest.mark.parametrize("web_built", (True, False))
def test_whole_wizard_on_a_fresh_home(tmp_path, no_real_world, web_built):
    home = tmp_path / "home"
    system = FakeSystem(replies=dict(HUB_REPLIES))
    repo = checkout(tmp_path / "repo", web_built)
    code, out = run_wizard(home, [], FULL, system, repo=repo)
    assert code == 0, out
    env = EnvFile(home / ".config/diablo/local.env")
    assert mode(env.path) == 0o600
    assert env.get("DIABLO_OWNER_NAME") == "Alex"
    assert env.get("DIABLO_TIMEZONE") == "America/Chicago"
    assert env.get("DIABLO_LOCALE") == "en-US"
    assert env.get("DIABLO_HUB_BIND") == "100.64.0.1"
    assert env.get("DIABLO_HUB_URL") == "http://100.64.0.1:8755"
    assert env.get("DIABLO_STANDBY_URL") == "http://boxb:8755"
    assert env.get("DIABLO_TAILNET") == "example.ts.net"
    assert env.get("DIABLO_HOME_SUBNET") == "192.0.2.0/24"
    assert env.get("DIABLO_DESKTOP_HOST") == "boxa"
    assert env.get("DIABLO_FLEET") == "boxa hub desktop t3 wake=00:00:5e:00:53:01; boxb standby"
    assert env.get("DIABLO_REPO_DIR") == str(repo)
    hub_config = TomlFile(home / "diablo-hub/config.toml")
    token = hub_config.get("hub_token")
    assert len(token) > 40 and mode(hub_config.path) == 0o600
    assert hub_config.get("telegram_bot_token") == BOT_TOKEN
    client = TomlFile(home / ".config/diablo/config.toml")
    assert client.get("hub_token") == token and client.get("hub_url") == "http://100.64.0.1:8755"
    for secret in (token, BOT_TOKEN, TTS_KEY, STT_KEY, "hue-key-not-real"):
        assert secret not in out
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("hub") == (DONE if web_built else "partial"), state.note("hub")
    assert TEXT["hub.copy_failed"].split("{")[0] not in out
    for step in ("welcome", "network", "brain", "talk", "voice", "hue", "t3", "values"):
        assert state.status(step) == DONE, (step, state.note(step), out)
    for step in ("phone", "orb", "mail", "reminders", "camera", "standby"):
        assert state.status(step) == SKIPPED
    assert not state.first_run
    assert "phone, orb, mail, reminders, camera, standby" in out
    assert (home / ".local/bin/diablo").resolve() == ROOT / "deploy" / "diablo"
    assert (home / ".local/share/zsh/site-functions/_diablo").resolve() == ROOT / "voice/completions/_diablo"
    assert (home / ".local/share/bash-completion/completions/diablo").resolve() == ROOT / "voice/completions/diablo.bash"
    unit = (home / "diablo-hub/deploy/diablo-hub.service.rendered").read_text()
    assert "@USER@" not in unit and "User=alex" in unit and f"{home}/diablo-hub" in unit
    commands = [" ".join(call) for call in system.calls]
    assert any(line.startswith("sudo sh -c install -m 644") for line in commands)
    assert any(line.startswith("uv venv -q --allow-existing --python 3.12") and "diablo-hub/venv" in line for line in commands)
    assert any(line.endswith("deploy/ears-install.sh") for line in commands)
    assert (home / ".config/room/bridge.toml").exists() and mode(home / ".config/room/bridge.toml") == 0o600
    puts = {url.rsplit("/", 1)[1]: body for method, url, headers, body in system.requests if method == "PUT"}
    assert puts["tts_api_key"] == {"value": TTS_KEY}
    assert puts["telegram_bot_token"] == {"value": BOT_TOKEN}
    assert puts["transcription_api_key"] == {"value": STT_KEY}
    assert puts["transcription_model"] == {"value": "whisper-large-v3-turbo"}
    helper = repo / "deploy" / "install-units.sh"
    for name in ("diablo-pool", "diablo-fast", "diablo-stagehand"):
        if helper.is_file():
            assert f"{helper} --enable --restart {name}.service" in commands, name
        else:
            assert (home / f".config/systemd/user/{name}.service").is_file(), name
            assert "@REPO@" not in (home / f".config/systemd/user/{name}.service").read_text()
            assert f"systemctl --user restart {name}.service" in commands
    assert (home / ".local/share/diablo/piper/piper").exists()
    assert (home / ".local/share/diablo/piper/voice.onnx").exists()
    assert all(headers.get("X-Diablo-Token") == token for method, url, headers, body in system.requests
               if "/v1/" in url and method in ("PUT", "POST"))


class FishSystem(FakeSystem):
    def __init__(self, results):
        super().__init__(replies=dict(HUB_REPLIES))
        self.results = list(results)
        self.keys = []

    def run(self, argv, *, input=None, **rest):
        argv = [str(part) for part in argv]
        if argv[-1] == "sample" and "fishvoice.py" in argv[1]:
            return Ran(0, json.dumps({"ok": True}))
        if argv[-1] == "test" and "fishvoice.py" in argv[1]:
            self.calls.append(argv)
            self.keys.append(input)
            return Ran(0, json.dumps(self.results.pop(0)))
        return super().run(argv, input=input, **rest)


def fish_puts(tmp_path, results):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_URL=http://100.64.0.1:8755\n")
    (env.parent / "config.toml").write_text('hub_token = "token-from-the-hub-not-real"\n')
    system = FishSystem(results)
    answers = {"welcome.roles": "desktop", "voice.tts": "fish", "voice.fish_key": "fish-key-not-real"}
    code, out = run_wizard(home, ["voice"], answers, system)
    puts = {url.rsplit("/", 1)[1]: body for method, url, headers, body in system.requests if method == "PUT"}
    assert "fish-key-not-real" not in out
    assert not any("fish-key-not-real" in part for call in system.calls for part in call)
    return system, puts, out


def test_fish_audio_is_tested_with_a_spoken_line_and_saved(tmp_path, no_real_world):
    system, puts, out = fish_puts(tmp_path, [
        {"ok": True, "voice": "voice-example", "model": "s3-pro", "ms": 120, "credit": "4.50"}])
    assert system.keys == ["fish-key-not-real"]
    assert puts["fish.api_key"] == {"value": "fish-key-not-real"}
    assert puts["fish.voice_id"] == {"value": "voice-example"}
    assert puts["fish.model"] == {"value": "s3-pro"}
    assert TEXT["voice.fish_worked"].format(ms=120) in out


def test_a_refused_fish_key_is_never_saved(tmp_path, no_real_world):
    system, puts, out = fish_puts(tmp_path, [{"ok": False, "why": "401"}] * 3)
    assert len(system.keys) == 3
    assert not any(name.startswith("fish.") for name in puts)
    assert out.count(TEXT["voice.fish_failed"].format(why="401")) == 3


def voice_puts(tmp_path, pick, stored, results=(), key=""):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_URL=http://100.64.0.1:8755\n")
    (env.parent / "config.toml").write_text('hub_token = "token-from-the-hub-not-real"\n')
    system = FishSystem(results)
    system.replies.update({("GET", f"/v1/settings/{name}"): Reply(200, {"key": name, "value": value})
                           for name, value in stored.items()})
    run_wizard(home, ["voice"], {"welcome.roles": "desktop", "voice.tts": pick, "voice.fish_key": key,
                                 "voice.tts_key": "cartesia-key-not-real", "voice.tts_voice": "voice-example"}, system)
    return {url.rsplit("/", 1)[1]: body["value"] for method, url, headers, body in system.requests if method == "PUT"}


def test_the_brain_step_writes_only_what_changes(tmp_path, no_real_world):
    for there, wanted in (("claude", []), ("api", ["claude"]), (None, [])):
        system = FakeSystem(replies=dict(HUB_REPLIES))
        system.replies[("GET", "/v1/settings/brain.backend")] = Reply(200, {"key": "brain.backend", "value": there})
        home = tmp_path / str(there) / "home"
        env = home / ".config/diablo/local.env"
        env.parent.mkdir(parents=True)
        env.write_text("DIABLO_HUB_URL=http://hub.example.com:8755\n")
        (env.parent / "config.toml").write_text('hub_token = "token-from-the-hub-not-real"\n')
        run_wizard(home, ["brain"], {"welcome.roles": "hub", "brain.kind": "claude"}, system)
        assert [body["value"] for method, url, _, body in system.requests if method == "PUT" and url.endswith("/brain.backend")] == wanted


def test_another_voice_takes_fish_out_of_the_order(tmp_path, no_real_world):
    from hub import voices
    stored = {"fish.api_key": "fish-key-not-real", "tts.order": "fish,cartesia,openai,kokoro,piper"}
    puts = voice_puts(tmp_path / "a", "cartesia", stored)
    assert voices.order({**stored, **puts}.get, keyring=False) == ["cartesia", "kokoro", "piper"]
    puts = voice_puts(tmp_path / "b", "none", {**stored, "tts_provider": "cartesia"})
    assert voices.order({**stored, "tts_provider": "cartesia", **puts}.get, keyring=False) == ["kokoro", "piper"]
    stored["tts.order"] = "kokoro,piper"
    puts = voice_puts(tmp_path / "c", "fish", stored)
    assert puts == {"tts.order": "fish,kokoro,piper"}


def test_a_new_fish_key_keeps_the_voice_already_chosen(tmp_path, no_real_world):
    puts = voice_puts(tmp_path, "fish", {"fish.voice_id": "mine", "fish.model": "s1"},
                      [{"ok": True, "voice": "voice-example", "model": "s3-pro"}], "new-key-not-real")
    assert puts["fish.api_key"] == "new-key-not-real"
    assert "fish.voice_id" not in puts and "fish.model" not in puts


def test_a_fish_key_with_a_stray_character_is_refused(monkeypatch):
    pytest.importorskip("httpx")
    from deploy.setup import fishvoice

    def speak(text, key, voice, stats=None):
        key.encode("ascii")

    monkeypatch.setattr(fishvoice.fishaudio, "speak", speak)
    assert fishvoice.test("half-a-key\u2026") == {"ok": False, "why": "UnicodeEncodeError"}


def test_a_skipped_step_is_picked_up_later_and_the_rest_is_kept(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("SOMETHING_ELSE=mine\nDIABLO_HUB_URL=http://100.64.0.1:8755\n")
    system = FakeSystem(replies=dict(HUB_REPLIES))
    answers = {"welcome.roles": "desktop", "talk.go": False}
    code, out = run_wizard(home, ["talk"], answers, system)
    assert code == 0
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("talk") == SKIPPED
    assert "diablo setup talk" in out
    code, out = run_wizard(home, ["status"], {}, system)
    assert "Still open" in out or "talk" in out
    hub_config = home / ".config/diablo/config.toml"
    hub_config.write_text('hub_token = "token-from-the-hub-not-real"\n')
    code, out = run_wizard(home, ["talk"], {"talk.stt": False, "talk.telegram": False}, system)
    assert State(home / ".config/diablo/setup-state.json").status("talk") == DONE, out
    assert "token-from-the-hub-not-real" not in out
    assert EnvFile(env).get("SOMETHING_ELSE") == "mine"
    code, out = run_wizard(home, ["talk"], {}, system)
    assert "Go through it again?" in out or TEXT["step.again"] in out


def test_steps_for_another_role_are_not_left_open(tmp_path, no_real_world):
    home = tmp_path / "home"
    code, out = run_wizard(home, ["hub"], {"welcome.roles": "desktop"}, FakeSystem())
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("hub") == "elsewhere"
    code, out = run_wizard(home, ["status"], {}, FakeSystem())
    assert "hub," not in out.split("Still open")[-1]


def test_a_step_that_applies_after_a_role_change_is_open_again(tmp_path, no_real_world):
    home = tmp_path / "home"
    run_wizard(home, ["hub"], {"welcome.roles": "desktop"}, FakeSystem())
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("hub") == "elsewhere"
    run_wizard(home, ["welcome"], {"welcome.go": True, "welcome.roles": "hub,desktop"}, FakeSystem())
    code, out = run_wizard(home, ["status"], {}, FakeSystem())
    assert "hub" in out.split(TEXT["summary.title"])[-1].split("diablo setup")[0]
    assert TEXT["summary.all_done"] not in out


def test_a_standby_without_the_hub_token_makes_none_of_its_own(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_BIND=100.64.0.2\nDIABLO_FLEET=boxa hub; boxb standby\n")
    answers = {"welcome.roles": "standby", "token.paste": ""}
    code, out = run_wizard(home, ["hub"], answers, FakeSystem())
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("hub") == "partial"
    assert TEXT["token.missing"] in state.note("hub")
    assert not TomlFile(home / "diablo-hub/config.toml").get("hub_token")
    assert not (home / ".config/diablo/config.toml").exists()


class OriginSystem(FakeSystem):
    origin = "git@github.com:you/diablo.git"

    def run(self, argv, **kwargs):
        if [str(part) for part in argv][-3:] == ["remote", "get-url", "origin"]:
            self.calls.append([str(part) for part in argv])
            return Ran(0, self.origin + "\n")
        return super().run(argv, **kwargs)


def test_the_hub_step_offers_the_checkouts_repo_for_autoship(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_BIND=100.64.0.1\n")
    run_wizard(home, ["hub"], {"welcome.roles": "hub"}, OriginSystem(replies=dict(HUB_REPLIES)))
    lines = env.read_text().splitlines()
    assert "DIABLO_REPO=you/diablo" in lines
    assert "DIABLO_OWN_REPO=you/diablo" in lines


UPSTREAM_ORIGIN = f"https://github.com/{steps.UPSTREAM}.git"


def repo_answers(tmp_path, before="", origin=UPSTREAM_ORIGIN, **answers):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True, exist_ok=True)
    env.write_text("DIABLO_HUB_BIND=100.64.0.1\n" + before)
    system = OriginSystem(replies=dict(HUB_REPLIES))
    system.origin = origin
    run_wizard(home, ["hub"], {"welcome.roles": "hub", **answers}, system)
    values = EnvFile(env).values()
    return values.get("DIABLO_REPO"), values.get("DIABLO_OWN_REPO")


def test_a_clone_of_upstream_neither_updates_itself_nor_owns_the_code(tmp_path, no_real_world):
    assert repo_answers(tmp_path) == ("", "none")


def test_a_clone_of_upstream_can_take_its_updates_without_owning_it(tmp_path, no_real_world):
    assert repo_answers(tmp_path, **{"hub.updates": True}) == (steps.UPSTREAM, "none")


def test_a_hub_that_already_follows_a_repo_keeps_it_as_his_own_code(tmp_path, no_real_world):
    assert repo_answers(tmp_path, f"DIABLO_REPO={steps.UPSTREAM}\n") == (steps.UPSTREAM, steps.UPSTREAM)


def test_updates_can_be_turned_off_again(tmp_path, no_real_world):
    before = "DIABLO_REPO=you/diablo\nDIABLO_OWN_REPO=none\n"
    assert repo_answers(tmp_path, before, **{"hub.updates": False}) == ("", "none")


def test_a_no_on_a_fork_is_still_a_no_on_the_next_run(tmp_path, no_real_world):
    fork = "git@github.com:you/diablo.git"
    assert repo_answers(tmp_path, origin=fork, **{"hub.updates": False}) == ("", "you/diablo")
    assert repo_answers(tmp_path, "DIABLO_REPO=\n", origin=fork) == ("", "you/diablo")


def test_upstream_is_not_his_own_code_once_updates_are_turned_off(tmp_path, no_real_world):
    assert repo_answers(tmp_path, f"DIABLO_REPO={steps.UPSTREAM}\n", **{"hub.updates": False}) == ("", "none")


def test_an_answers_file_that_names_a_repo_means_yes(tmp_path, no_real_world):
    assert repo_answers(tmp_path, **{"env.DIABLO_REPO": "you/other"}) == ("you/other", "none")


def test_a_standby_follows_updates_when_its_hub_does(tmp_path, no_real_world):
    for on, expected in ((["brain", "autoship"], steps.UPSTREAM), (["brain"], "")):
        home = tmp_path / str(len(on))
        env = home / ".config/diablo/local.env"
        env.parent.mkdir(parents=True)
        env.write_text("DIABLO_HUB_BIND=100.64.0.2\nDIABLO_HUB_URL=http://100.64.0.1:8755\n")
        (env.parent / "config.toml").write_text('hub_token = "test-hub-token"\n')
        system = OriginSystem(replies={**HUB_REPLIES, ("GET", "/v1/components"): Reply(200, {"on": on})})
        system.origin = UPSTREAM_ORIGIN
        run_wizard(home, ["hub"], {"welcome.roles": "standby", "token.paste": "test-hub-token"}, system)
        assert EnvFile(env).values().get("DIABLO_REPO") == expected


def test_the_repos_are_saved_before_the_hub_starts(tmp_path, no_real_world, monkeypatch):
    seen = {}
    monkeypatch.setattr(steps, "install_hub_unit", lambda ctx, standby: seen.update(EnvFile(ctx.paths.local_env).values()) or ["stop"])
    repo_answers(tmp_path, "DIABLO_REPO=you/diablo\n", **{"hub.updates": False})
    assert seen["DIABLO_REPO"] == "" and seen["DIABLO_OWN_REPO"] == "none"


class Stranger(FakeSystem):
    def __init__(self, tools=("rsync", "git", "python3"), venv_fails=False, **kwargs):
        super().__init__(tools=tools, **kwargs)
        self.venv_fails = venv_fails

    def language(self):
        return ""

    def run(self, argv, **kwargs):
        line = " ".join(str(part) for part in argv)
        if self.venv_fails and line.startswith("python3 -m venv"):
            self.calls.append([str(part) for part in argv])
            return Ran(1, "ensurepip is not available, install the python3-venv package", "")
        return super().run(argv, **kwargs)


def test_a_box_without_tailscale_listens_everywhere_and_is_found_on_its_lan(tmp_path, no_real_world):
    home = tmp_path / "home"
    answers = {"welcome.roles": "hub", "welcome.name": "Alex", "network.alias": "boxa"}
    code, out = run_wizard(home, ["welcome", "network"], answers, Stranger())
    env = EnvFile(home / ".config/diablo/local.env")
    assert env.get("DIABLO_HUB_BIND") == "192.0.2.10", out
    assert env.get("DIABLO_HUB_URL") == "http://192.0.2.10:8755"
    assert env.get("DIABLO_LOCALE") == "en-US"
    assert not env.get("DIABLO_TAILNET")
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("welcome") == DONE and state.status("network") == DONE


def test_the_https_address_of_a_door_on_the_hub_is_found(tmp_path, no_real_world):
    class Door(FakeSystem):
        def run(self, argv, **kwargs):
            if argv[0] == "tailscale" and argv[1].endswith("/diablo-door/tailscaled.sock"):
                return Ran(0, json.dumps({"Self": {"DNSName": "diablo.example.ts.net."}}))
            return super().run(argv, **kwargs)

    for name, system, found in (("door", Door(), "https://diablo.example.ts.net"), ("none", FakeSystem(), "")):
        home = tmp_path / name
        answers = {"welcome.roles": "hub", "welcome.name": "Alex", "network.alias": "boxa"}
        run_wizard(home, ["welcome", "network"], answers, system)
        assert (EnvFile(home / ".config/diablo/local.env").get("DIABLO_HTTPS_URL") or "") == found


def test_the_https_address_is_kept_the_way_the_hub_takes_it(tmp_path, no_real_world):
    from hub import devices

    for at, given in enumerate(("diablo.example.ts.net", "https://diablo.example.ts.net/app/", "https://diablo.example.ts.net")):
        home = tmp_path / str(at)
        answers = {"welcome.roles": "hub", "welcome.name": "Alex", "network.alias": "boxa", "env.DIABLO_HTTPS_URL": given}
        run_wizard(home, ["welcome", "network"], answers, FakeSystem())
        kept = EnvFile(home / ".config/diablo/local.env").get("DIABLO_HTTPS_URL")
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DIABLO_HTTPS_URL", kept)
            assert devices.https_url() == kept == "https://diablo.example.ts.net"


def test_a_hub_listening_everywhere_is_checked_on_this_machine(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_BIND=0.0.0.0\n")
    system = FakeSystem(replies=dict(HUB_REPLIES))
    run_wizard(home, ["hub"], {"welcome.roles": "hub"}, system)
    assert any(url == "http://127.0.0.1:8755/v1/health" for method, url, headers, body in system.requests)
    assert State(home / ".config/diablo/setup-state.json").status("hub") in (DONE, "partial")


def test_a_hub_on_its_own_asks_for_the_address_phones_use(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_BIND=0.0.0.0\n")
    run_wizard(home, ["hub"], {"welcome.roles": "hub"}, Stranger(replies=dict(HUB_REPLIES)))
    assert EnvFile(env).get("DIABLO_HUB_URL") == "http://192.0.2.10:8755"


def test_a_public_address_is_never_the_default(tmp_path, no_real_world):
    class Public(Stranger):
        def lan_ip(self):
            return "1.1.1.1"

    home = tmp_path / "home"
    answers = {"welcome.roles": "hub", "welcome.name": "Alex", "network.alias": "boxa"}
    run_wizard(home, ["welcome", "network"], answers, Public())
    assert not EnvFile(home / ".config/diablo/local.env").get("DIABLO_HUB_BIND")


def test_a_hub_whose_packages_did_not_install_is_not_started(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_BIND=0.0.0.0\n")
    system = Stranger(venv_fails=True, replies=dict(HUB_REPLIES))
    code, out = run_wizard(home, ["hub"], {"welcome.roles": "hub"}, system, repo=checkout(tmp_path / "repo", built=False))
    state = State(home / ".config/diablo/setup-state.json")
    assert state.status("hub") == "failed"
    assert TEXT["hub.not_started"] in state.note("hub")
    assert "python3-venv" in out
    assert "astral.sh/uv/install.sh" in out
    assert TEXT["hub.no_bun"].split(";")[0] in out
    assert not any(call[0] == "sudo" for call in system.calls)


def test_a_phone_without_a_drawn_qr_is_told_to_type_the_code(tmp_path, no_real_world):
    home = tmp_path / "home"
    env = home / ".config/diablo/local.env"
    env.parent.mkdir(parents=True)
    env.write_text("DIABLO_HUB_URL=http://192.0.2.10:8755\n")
    (home / ".config/diablo/config.toml").write_text('hub_token = "not-a-real-token"\n')
    answers = {"welcome.roles": "hub", "phone.installed": "", "phone.scanned": ""}
    code, out = run_wizard(home, ["phone"], answers, Stranger(replies=dict(HUB_REPLIES)))
    assert "diablo://pair?host=x&code=ABCDEFGH" in out
    assert "scan this QR code" not in out


def test_dry_run_touches_nothing_outside_its_own_home(tmp_path, no_real_world):
    home = tmp_path / "dry"
    out = io.StringIO()
    console = Console(out=out, inp=io.StringIO(""), assume_yes=True, color=False)
    code = wizard.main(["--dry-run", "--home", str(home)], console=console)
    text = out.getvalue()
    assert "would run: tailscale ip -4" in text
    assert (home / ".config/diablo/setup-state.json").exists()
    assert code in (0, 1)


def test_dry_run_never_shows_a_bot_token(tmp_path, no_real_world):
    out = io.StringIO()
    console = Console(out=out, inp=io.StringIO(""), color=False, answers={
        "welcome.roles": "desktop", "talk.telegram": True, "talk.bot_token": BOT_TOKEN})
    wizard.main(["--dry-run", "--home", str(tmp_path / "dry"), "talk"], console=console)
    assert "would ask: GET https://api.telegram.org/bot(hidden)/getMe" in out.getvalue()
    assert BOT_TOKEN not in out.getvalue()


def test_unknown_steps_are_refused(capsys):
    assert wizard.main(["nonsense"]) == 2
    assert "Unknown step" in capsys.readouterr().err


def test_completions_cover_every_step_and_command():
    zsh = (ROOT / "voice/completions/_diablo").read_text()
    bash = (ROOT / "voice/completions/diablo.bash").read_text()
    for step in [step.name for step in wizard.STEPS] + list(wizard.COMMANDS):
        assert re.search(rf"'{step}:", zsh), step
        assert re.search(rf"\b{step}\b", bash.split("steps=")[1].splitlines()[0]), step
    cli = (ROOT / "deploy/diablo").read_text()
    commands = set(re.findall(r'args\[0\] == "([^"]+)"', cli))
    assert "setup" in commands
    for command in commands:
        assert f"'{command}:" in zsh, command
        assert command in bash.split("compgen -W \"")[1].split('"')[0], command
    for flag in ("--answers", "--yes", "--dry-run", "--home"):
        assert flag in zsh and flag in bash


def test_every_string_the_wizard_uses_exists_and_has_no_dashes():
    used = set()
    for path in (ROOT / "deploy/setup").glob("*.py"):
        used |= set(re.findall(r'\bt\(\s*"([^"]+)"', path.read_text()))
    used |= {f"{step.name}.{part}" for step in wizard.STEPS for part in ("title", "payoff")}
    assert not sorted(key for key in used if key not in TEXT)
    for key, value in TEXT.items():
        assert "\u2014" not in value and "\u2013" not in value, key


def test_the_diablo_command_runs_setup(tmp_path):
    done = subprocess.run([sys.executable, str(ROOT / "deploy/diablo"), "setup", "steps"],
                          capture_output=True, text=True, env={**os.environ, "HOME": str(tmp_path)})
    assert done.returncode == 0
    assert done.stdout.split()[0] == "welcome"
