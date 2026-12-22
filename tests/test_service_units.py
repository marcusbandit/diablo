"""The unit files a box gets for the default checkout, as they are in tests/golden/units.txt (#882, step 13)."""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deploy import services

GOLDEN = ROOT / "tests" / "golden" / "units.txt"
HOME, REPO, LOGIN = "/home/you", "/home/you/Projects/diablo", "you"
SYSTEM = "diablo-hub.service"


def golden():
    parts = GOLDEN.read_text().split("=== ")[1:]
    return {name: text for name, _, text in (part.partition("\n") for part in parts)}


def filled(text):
    return text.replace("@REPO@", REPO).replace("@HOME@", HOME).replace("@USER@", LOGIN)


def installed(name):
    """What install-units.sh writes for a user unit, and what the hub's setup writes for the system one."""
    if name == SYSTEM:
        return filled((ROOT / "deploy" / name).read_text())
    done = subprocess.run(["sh", str(ROOT / "deploy" / "install-units.sh"), "--print", name], capture_output=True, text=True, timeout=20,
                          env={"HOME": HOME, "PATH": "/usr/bin:/bin", "DIABLO_REPO_DIR": REPO, "DIABLO_LOCAL_ENV": "/nonexistent"})
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_every_unit_is_in_the_golden():
    assert sorted(golden()) == sorted(path.name for ending in ("service", "timer") for path in (ROOT / "deploy").glob(f"*.{ending}"))


@pytest.mark.parametrize("name", sorted(golden()) if GOLDEN.exists() else [])
def test_the_installed_unit_is_what_it_was(name):
    assert installed(name) == golden()[name]


def test_the_table_writes_the_same_units():
    assert {name: filled(text) for name, text in services.units().items()} == golden()


def test_the_files_in_deploy_are_what_the_table_writes():
    for name, text in services.units().items():
        assert (ROOT / "deploy" / name).read_text() == text, f"{name}: run python3 -m deploy.services --write"


def test_every_service_says_where_it_runs_and_who_installs_it():
    names = [one.name for one in services.SERVICES]
    assert len(names) == len(set(names))
    for one in services.SERVICES:
        assert one.box in ("desktop", "hub", "standby", "any") and one.needs, one.name
        if one.by.startswith("deploy/"):
            script = (ROOT / one.by).read_text()
            assert one.by.endswith("install-units.sh") or one.name in script, one.name
    assert services.installed_by("diablo setup voice") == ("diablo-pool", "diablo-fast", "diablo-stagehand")


def test_systemd_writes_a_service_and_starts_it(tmp_path):
    ran = []

    def run(argv, timeout=0):
        ran.append(" ".join(argv[2:]))
        return SimpleNamespace(ok=True, out="active\n")

    for name in ("diablo-pool", "diablo-people-scan"):
        assert services.systemd.install(run, services.service(name), tmp_path, filled)
    assert ran == ["daemon-reload", "enable -q diablo-pool.service", "restart diablo-pool.service",
                   "daemon-reload", "enable -q diablo-people-scan.timer", "restart diablo-people-scan.timer"]
    for name in ("diablo-pool.service", "diablo-people-scan.service", "diablo-people-scan.timer"):
        assert (tmp_path / name).read_text() == golden()[name]
    assert services.systemd.active(run, "diablo-pool")


def test_the_other_systems_say_they_cannot_yet(tmp_path):
    assert services.manager("linux") is services.systemd
    for platform, word in (("darwin", "macOS"), ("win32", "Windows")):
        keeper = services.manager(platform)
        assert keeper.active(None, "diablo-pool") is False
        with pytest.raises(NotImplementedError, match=word):
            keeper.install(None, services.service("diablo-pool"), tmp_path, filled)
        with pytest.raises(NotImplementedError, match=word):
            keeper.files(services.service("diablo-pool"))
