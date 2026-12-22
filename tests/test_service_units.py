"""The unit files a box gets for the default checkout, as they are in tests/golden/units.txt (#882, step 13)."""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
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
