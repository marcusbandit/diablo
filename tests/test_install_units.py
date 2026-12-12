"""deploy/install-units.sh renders the user units for the box they run on, and deploy/env.sh finds
the boxes the deploy scripts reach by their role (#449)."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "deploy" / "install-units.sh"
ENV_SH = ROOT / "deploy" / "env.sh"


class InstallUnitsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.local_env = self.home / "local.env"
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.calls = self.home / "systemctl.log"
        stub = self.bin / "systemctl"
        stub.write_text(f'#!/bin/sh\necho "$*" >> "{self.calls}"\n')
        stub.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, **env):
        base = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "DIABLO_LOCAL_ENV": str(self.local_env)}
        return subprocess.run(["sh", str(INSTALL), *args], capture_output=True, text=True, env={**base, **env}, timeout=20)

    def test_no_unit_in_the_repo_names_a_checkout_path(self):
        retiring = {"diablo-pool.service"}
        for unit in list((ROOT / "deploy").glob("*.service")) + list((ROOT / "deploy").glob("*.timer")):
            text = unit.read_text()
            if unit.name not in retiring:
                self.assertNotIn("Projects/diablo", text, unit.name)
            self.assertNotRegex(text, r"\b100\.\d+\.\d+\.\d+|\b192\.168\.", unit.name)

    def test_a_path_sed_would_mangle_is_refused(self):
        for repo in ("/srv/a&b/diablo", "/srv/a\\b/diablo", "/srv/a#b/diablo"):
            done = self.run_script("--print", "diablo-stt.service", DIABLO_REPO_DIR=repo)
            self.assertEqual(done.returncode, 1, repo)
            self.assertIn("cannot take", done.stderr)
            self.assertEqual(done.stdout, "")

    def test_the_checkout_this_script_is_in_is_the_default(self):
        done = self.run_script("--print", "diablo-ears")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"WorkingDirectory={ROOT}\n", done.stdout)
        self.assertIn(f"ExecStart={ROOT}/.venv-voice/bin/python -m voice.ears run", done.stdout)
        self.assertNotIn("@REPO@", done.stdout)

    def test_local_env_names_the_checkout(self):
        self.local_env.write_text('DIABLO_HUB_URL=http://100.64.0.1:8755\nexport DIABLO_REPO_DIR="~/src/diablo"\n')
        done = self.run_script("--print", "diablo-presence.service", "diablo-stt.service")
        self.assertEqual(done.returncode, 0, done.stderr)
        repo = f"{self.home}/src/diablo"
        self.assertIn(f"ExecStartPre={repo}/deploy/wait-for-wayland.sh 60", done.stdout)
        self.assertIn(f"ExecStart=/usr/bin/qs -p {repo}/presence", done.stdout)
        self.assertIn(f"exec {repo}/.venv-stt/bin/python -m voice.stt_server", done.stdout)

    def test_the_environment_wins_over_local_env(self):
        self.local_env.write_text("DIABLO_REPO_DIR=/srv/other\n")
        done = self.run_script("--print", "diablo-backup.service", DIABLO_REPO_DIR="/srv/diablo")
        self.assertIn("ExecStart=/srv/diablo/deploy/backup-hub.sh", done.stdout)

    def test_a_relative_checkout_is_refused(self):
        done = self.run_script("--print", "diablo-ears", DIABLO_REPO_DIR="src/diablo")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("absolute", done.stderr)

    def test_the_hub_unit_is_left_to_hub_install(self):
        done = self.run_script("--print", "diablo-hub.service")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("hub-install.sh", done.stderr)
        self.assertNotIn("diablo-hub.service", self.run_script("--list").stdout)

    def test_install_writes_the_unit_and_reloads(self):
        done = self.run_script("--enable", "--restart", "diablo-stt", DIABLO_REPO_DIR="/srv/diablo")
        self.assertEqual(done.returncode, 0, done.stderr)
        unit = (self.home / ".config" / "systemd" / "user" / "diablo-stt.service").read_text()
        self.assertIn("WorkingDirectory=/srv/diablo\n", unit)
        self.assertEqual(self.calls.read_text().splitlines(),
                         ["--user daemon-reload", "--user enable -q diablo-stt.service", "--user restart diablo-stt.service"])

    def test_stt_binds_where_local_env_says_else_to_the_tailnet(self):
        unit = (ROOT / "deploy" / "diablo-stt.service").read_text()
        self.assertIn("EnvironmentFile=-%h/.config/diablo/local.env", unit)
        start = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
        script = start.split("-c '", 1)[1].rsplit("'", 1)[0].replace("$$", "$")
        script = script.replace("exec @REPO@/.venv-stt/bin/python -m voice.stt_server", "echo")
        stub = self.bin / "tailscale"
        stub.write_text("#!/bin/sh\necho 100.64.0.9\n")
        stub.chmod(0o755)
        env = {"PATH": f"{self.bin}:/usr/bin:/bin"}
        out = subprocess.run(["sh", "-c", script], capture_output=True, text=True, env=env, timeout=10).stdout
        self.assertEqual(out.split(), ["--host", "100.64.0.9", "--port", "8757"])
        env.update(DIABLO_STT_BIND="100.64.0.3", DIABLO_STT_PORT="9757")
        out = subprocess.run(["sh", "-c", script], capture_output=True, text=True, env=env, timeout=10).stdout
        self.assertEqual(out.split(), ["--host", "100.64.0.3", "--port", "9757"])


class EnvShTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.local_env = Path(self.tmp.name) / "local.env"

    def tearDown(self):
        self.tmp.cleanup()

    def host(self, key, role, **env):
        script = f'. "{ENV_SH}"; diablo_host {key} {role}'
        base = {"HOME": self.tmp.name, "PATH": "/usr/bin:/bin", "DIABLO_LOCAL_ENV": str(self.local_env)}
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, env={**base, **env}, timeout=10)

    def test_the_fleet_names_the_box_by_role(self):
        self.local_env.write_text('DIABLO_FLEET="box-hub hub t3; box-standby standby t3; box-desk desktop t3 wake=00:11:22:33:44:55"\n')
        self.assertEqual(self.host("DIABLO_PI", "hub").stdout, "box-hub")
        self.assertEqual(self.host("DIABLO_STANDBY", "standby").stdout, "box-standby")

    def test_a_role_counts_wherever_it_stands_in_the_entry(self):
        self.local_env.write_text('DIABLO_FLEET="box-one t3 hub; box-two desktop standby wake=00:00:5e:00:53:01"\n')
        self.assertEqual(self.host("DIABLO_PI", "hub").stdout, "box-one")
        self.assertEqual(self.host("DIABLO_STANDBY", "standby").stdout, "box-two")

    def test_the_old_key_wins_over_the_fleet(self):
        self.local_env.write_text("DIABLO_FLEET=box-hub hub\nDIABLO_PI=pibox\n")
        self.assertEqual(self.host("DIABLO_PI", "hub").stdout, "pibox")
        self.assertEqual(self.host("DIABLO_PI", "hub", DIABLO_PI="otherbox").stdout, "otherbox")

    def test_no_box_stops_with_the_key_to_set(self):
        done = self.host("DIABLO_STANDBY", "standby")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertIn("DIABLO_STANDBY", done.stderr)

    def test_no_deploy_script_names_a_box(self):
        names = re.compile(r"\b(DIABLO_PI|DIABLO_STANDBY):-[a-z]")
        for script in (ROOT / "deploy").glob("*.sh"):
            self.assertNotRegex(script.read_text(), names, script.name)


if __name__ == "__main__":
    unittest.main()
