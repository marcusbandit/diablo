"""The desk's platform adapters (docs/platform.md). Nothing here asks the real machine: every
subprocess call is faked and answered from the test."""

import inspect
import json
import subprocess
from types import SimpleNamespace

import pytest

from voice import config
from voice import platform as plat
from voice.platform import base, linux_hyprland, macos, null, windows


@pytest.fixture
def shell(monkeypatch):
    """Answers subprocess.run and Popen from a table of {program: (code, stdout)} and records each command."""
    calls, answers = [], {}

    def run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        code, out = answers.get(cmd[0], (1, ""))
        if kwargs.get("text"):
            return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")
        return subprocess.CompletedProcess(cmd, code, stdout=out.encode(), stderr=b"")

    def popen(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return SimpleNamespace(args=cmd, wait=lambda timeout=None: 0, poll=lambda: 0, terminate=lambda: None)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", popen)
    return SimpleNamespace(calls=calls, answers=answers)


# ---- picking one -----------------------------------------------------------

def test_auto_picks_hyprland_only_on_linux_under_hyprland():
    under = {"HYPRLAND_INSTANCE_SIGNATURE": "abc"}
    assert plat.pick("auto", under, "linux") == "linux_hyprland"
    assert plat.pick("auto", {}, "linux") == "null"
    assert plat.pick("auto", under, "darwin") == "null"
    assert plat.pick("auto", {}, "win32") == "null"
    assert plat.pick("", under, "linux") == "linux_hyprland"


def test_a_named_platform_wins_over_auto():
    assert plat.pick("null", {"HYPRLAND_INSTANCE_SIGNATURE": "abc"}, "linux") == "null"
    assert plat.pick("linux-hyprland", {}, "darwin") == "linux_hyprland"
    assert plat.pick("macOS", {}, "linux") == "macos"
    assert plat.pick("windows", {}, "linux") == "windows"


def test_an_unknown_platform_runs_without_one():
    assert plat.pick("beos", {"HYPRLAND_INSTANCE_SIGNATURE": "abc"}, "linux") == "null"


def test_the_config_defaults_to_auto():
    assert config.DEFAULTS["platform"] == "auto"


def test_current_reads_the_config_key():
    assert type(plat.current({"platform": "null"}, {}, "linux")) is null.NullPlatform
    assert type(plat.current({}, {"HYPRLAND_INSTANCE_SIGNATURE": "x"}, "linux")) is linux_hyprland.LinuxHyprland
    assert type(plat.current({"platform": "auto"}, {}, "linux")) is null.NullPlatform
    assert type(plat.current({"platform": "macos"}, {}, "linux")) is macos.MacOS
    assert type(plat.current({"platform": "windows"}, {}, "linux")) is windows.Windows


def test_the_package_leaves_the_standard_platform_module_alone():
    import platform

    assert platform is not plat
    assert platform.system()


def test_a_process_that_keeps_reading_never_settles_on_null_for_a_missing_session(monkeypatch):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    picked = {}
    for name, cfg, system in (("linux", {}, "linux"), ("named", {"platform": "null"}, "linux"), ("mac", {}, "darwin")):
        plat.standing.cache_clear()
        monkeypatch.setattr(config, "load_config", lambda cfg=cfg: cfg)
        monkeypatch.setattr(plat.sys, "platform", system)
        picked[name] = plat.standing().name
    plat.standing.cache_clear()
    assert picked == {"linux": "linux_hyprland", "named": "null", "mac": "null"}


def test_a_broken_config_counts_as_auto(monkeypatch):
    def broken():
        raise ValueError("not toml")

    plat.standing.cache_clear()
    monkeypatch.setattr(config, "load_config", broken)
    monkeypatch.setattr(plat.sys, "platform", "linux")
    assert plat.standing().name == "linux_hyprland"
    plat.standing.cache_clear()


# ---- the null adapter -------------------------------------------------------

def seam_methods(adapter):
    for seam in base.SEAMS:
        part = getattr(adapter, seam)
        for name, method in inspect.getmembers(part, inspect.ismethod):
            if not name.startswith("_"):
                yield seam, name, method


def sample_args(method):
    values = {"rate": 16000, "path": "/tmp/x.wav", "output_id": 1, "index": 1, "values": [1.0], "target": "editor",
              "address": "0x1", "x": 1, "y": 2, "clicks": 1, "combo": "ctrl+l", "text": "hi", "region": (0, 0, 10, 10),
              "window": {}, "monitors": [], "part": "active", "action": "play", "title": "t", "query": "files", "name": "files", "number": 3,
              "player": "spotify", "image": b"P6", "on": True, "url": "https://example.com", "sink": None}
    params = inspect.signature(method).parameters.values()
    return [values[p.name] for p in params if p.default is inspect.Parameter.empty]


READS_EMPTY = {
    ("audio", "default_output"): "", ("mixer", "volume"): None, ("mixer", "streams"): None, ("mixer", "nodes"): None,
    ("windows", "windows"): None, ("windows", "active"): {}, ("windows", "monitors"): [], ("windows", "cursor"): None,
    ("windows", "look"): None, ("windows", "holder"): "", ("media", "statuses"): {},
    ("capture", "screenshot"): None, ("ocr", "ocr"): None, ("accessibility", "available"): False,
    ("accessibility", "listing"): None,
    ("clipboard", "read"): None, ("media", "players"): {}, ("media", "playing"): [], ("media", "status"): "",
    ("lock", "locked"): None, ("lock", "secured"): None,
    ("idle", "idle_s"): None, ("launch", "apps"): [], ("launch", "find_app"): None,
    ("overlay", "draws"): False, ("overlay", "boxes"): [],
}

SAYS_WHY = {("windows", "find"), ("capture", "grab"), ("capture", "monitor"), ("ocr", "read")}


@pytest.mark.parametrize("adapter", [null.NullPlatform(), macos.MacOS(), windows.Windows()], ids=lambda a: a.name)
def test_null_supports_nothing_and_reads_empty(adapter, shell):
    assert adapter.capabilities() == set()
    assert not any(adapter.has(seam) for seam in base.SEAMS)
    seen = set()
    for seam, name, method in seam_methods(adapter):
        seen.add((seam, name))
        if (seam, name) in READS_EMPTY:
            assert method(*sample_args(method)) == READS_EMPTY[(seam, name)], (seam, name)
        elif (seam, name) in SAYS_WHY:
            found, why = method(*sample_args(method))
            assert found is None and why
        else:
            with pytest.raises(plat.Unsupported) as raised:
                method(*sample_args(method))
            assert raised.value.seam == seam
    assert set(READS_EMPTY) <= seen
    assert shell.calls == []


def test_the_stubs_are_null_underneath():
    assert issubclass(macos.MacOS, null.NullPlatform)
    assert issubclass(windows.Windows, null.NullPlatform)


def test_every_protocol_method_has_a_null_one():
    adapter = null.NullPlatform()
    protocols = {"audio": base.Audio, "mixer": base.Mixer, "windows": base.Windows, "input": base.Input,
                 "capture": base.Capture, "ocr": base.Ocr, "accessibility": base.Accessibility,
                 "clipboard": base.Clipboard, "media": base.Media, "lock": base.Lock, "idle": base.Idle,
                 "notify": base.Notify, "launch": base.Launch, "ipc": base.Ipc, "overlay": base.Overlay}
    assert set(protocols) == set(base.SEAMS)
    for seam, protocol in protocols.items():
        wanted = {n for n, _ in inspect.getmembers(protocol, inspect.isfunction) if not n.startswith("_")}
        assert wanted, seam
        assert wanted <= set(dir(getattr(adapter, seam))), seam


# ---- linux with hyprland ------------------------------------------------------

def test_the_lock_is_secured_as_the_hubs_guard_counts_it(monkeypatch):
    from hub import lockguard

    lock, ran = linux_hyprland.LinuxHyprland().lock, []
    for said, hint, secured in (("true", "no", True), ("false", "yes", True), ("false", "no", False), ("no compositor", "no", None)):
        def run(argv, **_):
            ran.append(argv)
            return SimpleNamespace(returncode=0, stdout=f"{said}\n{lockguard.MARK}\nActive=yes\nLockedHint={hint}\n")

        monkeypatch.setattr(lockguard.probe, "__defaults__", (run, None))
        assert lock.secured() is secured
    assert ran == [["bash", "-c", lockguard.PROBE]] * 4


def test_linux_hyprland_reports_what_it_implements():
    adapter = linux_hyprland.LinuxHyprland()
    caps = adapter.capabilities()
    assert caps == {"audio", "mixer", "windows", "input", "capture", "ocr", "accessibility", "clipboard", "media",
                    "lock", "notify", "launch", "ipc", "overlay"}
    assert caps <= set(base.SEAMS)
    assert adapter.report() == {**dict.fromkeys(caps, True), "idle": False}
    assert set(null.NullPlatform().report().values()) == {False}
    for seam in base.SEAMS:
        part = type(getattr(adapter, seam))
        own = {name for name, value in vars(part).items() if callable(value) and not name.startswith("_")}
        if seam in caps:
            assert own, f"{seam} is reported but wraps nothing"
            assert part.__module__ == linux_hyprland.__name__
        else:
            assert part.__module__ == null.__name__, f"{seam} is implemented but not reported"


def test_linux_idle_is_unknown_until_the_desk_has_a_source():
    adapter = linux_hyprland.LinuxHyprland()
    assert not adapter.has("idle")
    assert adapter.idle.idle_s() is None


def test_linux_windows_come_from_hyprctl_mapped_only(shell):
    shell.answers["hyprctl"] = (0, json.dumps([{"address": "0x1", "class": "editor", "mapped": True},
                                               {"address": "0x2", "class": "ghost", "mapped": False}]))
    rows = linux_hyprland.LinuxHyprland().windows.windows()
    assert [row["address"] for row in rows] == ["0x1"]
    assert shell.calls[0][:3] == ["hyprctl", "-j", "clients"]


def test_linux_look_is_the_compositors_own_answer(shell):
    seam = linux_hyprland.LinuxHyprland().windows
    shell.answers["hyprctl"] = (0, json.dumps([{"address": "0x2", "class": "ghost", "mapped": False}]))
    assert [row["address"] for row in seam.look("windows")] == ["0x2"]
    seam.look("monitors", instance=0)
    assert shell.calls == [["hyprctl", "-j", "clients"], ["hyprctl", "-i", "0", "-j", "monitors"]]
    shell.answers["hyprctl"] = (0, "{}")
    assert seam.look("active") == {}
    shell.answers["hyprctl"] = (3, "no compositor")
    assert seam.look("active") is None


def test_linux_statuses_name_every_player_instance(shell):
    shell.answers["playerctl"] = (0, "spotify\tPlaying\nmpv.instance7\tPaused\n")
    assert linux_hyprland.LinuxHyprland().media.statuses() == {"spotify": "playing", "mpv.instance7": "paused"}


def test_linux_lock_is_known_only_when_hyprctl_says_so(shell):
    lock = linux_hyprland.LinuxHyprland().lock
    shell.answers["hyprctl"] = (0, json.dumps({"locked": False}))
    assert lock.locked() is False
    shell.answers["hyprctl"] = (0, json.dumps({"locked": True}))
    assert lock.locked() is True
    shell.answers["hyprctl"] = (1, "")
    assert lock.locked() is None


def test_linux_keys_go_through_ydotool(shell):
    shell.answers["ydotool"] = (0, "")
    assert linux_hyprland.LinuxHyprland().input.key("ctrl+l") == (True, "")
    assert shell.calls[-1][0] == "ydotool"
    shell.answers["ydotool"] = (1, "")
    ok, why = linux_hyprland.LinuxHyprland().input.key("ctrl+l")
    assert not ok and "ydotool" in why


def test_linux_monitor_taps_the_default_sink(shell):
    shell.answers["pactl"] = (0, "speakers\n")
    linux_hyprland.LinuxHyprland().audio.monitor(16000)
    assert shell.calls[0] == ["pactl", "get-default-sink"]
    assert shell.calls[1][0] == "parec" and "--device=speakers.monitor" in shell.calls[1]


def test_linux_monitor_never_falls_back_to_the_microphone(shell):
    with pytest.raises(OSError):
        linux_hyprland.LinuxHyprland().audio.monitor(16000)
    assert [call[0] for call in shell.calls] == ["pactl"]


def test_auto_finds_a_session_the_process_did_not_inherit(monkeypatch):
    from voice import window

    monkeypatch.setattr(window, "session_env", lambda: {"HYPRLAND_INSTANCE_SIGNATURE": "abc"})
    assert plat.pick("auto", system="linux") == "linux_hyprland"
    monkeypatch.setattr(window, "session_env", dict)
    assert plat.pick("auto", system="linux") == "null"


def test_linux_set_soft_reads_the_streams_and_says_when_nothing_changed(shell):
    node = {"id": 7, "type": "PipeWire:Interface:Node",
            "info": {"props": {"media.class": "Stream/Output/Audio", "object.serial": 57}}}
    shell.answers["pw-dump"] = (0, json.dumps([node]))
    shell.answers["pw-cli"] = (0, "")
    assert linux_hyprland.LinuxHyprland().mixer.set_soft(57, [6000]) == (True, "")
    assert shell.calls[-1][:3] == ["pw-cli", "set-param", "7"]
    assert linux_hyprland.LinuxHyprland().mixer.set_soft(58, [6000])[0] is False
    shell.answers["pw-cli"] = (1, "")
    assert linux_hyprland.LinuxHyprland().mixer.set_soft(57, [6000])[0] is False


def test_linux_screenshot_is_none_when_grim_cannot_run(monkeypatch):
    from voice import clean

    for error in (FileNotFoundError("grim"), subprocess.TimeoutExpired("grim", 10)):
        def grim(args, error=error):
            raise error

        monkeypatch.setattr(clean, "grim", grim)
        assert linux_hyprland.LinuxHyprland().capture.screenshot() is None


def test_linux_clipboard_says_when_the_copy_failed(shell):
    clipboard = linux_hyprland.LinuxHyprland().clipboard
    assert clipboard.write("hi") == (False, "wl-copy failed")
    shell.answers["wl-copy"] = (0, "")
    assert clipboard.write("hi") == (True, "")


def test_linux_control_reaches_the_named_player(shell):
    media = linux_hyprland.LinuxHyprland().media
    shell.answers["playerctl"] = (0, "")
    assert media.control("pause", "spotify") == (True, "")
    assert shell.calls == [["playerctl", "-p", "spotify", "pause"]]
    media.control("toggle", "spotify")
    assert shell.calls[-1] == ["playerctl", "-p", "spotify", "play-pause"]


def test_linux_control_without_a_player_presses_the_key_only_when_it_changes_something(shell):
    media = linux_hyprland.LinuxHyprland().media
    shell.answers.update(playerctl=(0, "spotify|Playing\n"), ydotool=(0, ""))
    assert media.control("play") == (True, "")
    assert all(call[0] == "playerctl" for call in shell.calls)
    assert media.control("pause") == (True, "")
    assert shell.calls[-1][0] == "ydotool"


def test_linux_players_come_from_playerctl(shell):
    shell.answers["playerctl"] = (0, "spotify|Playing\nmpv|Paused\n")
    assert linux_hyprland.LinuxHyprland().media.players() == {"spotify": "Playing", "mpv": "Paused"}
