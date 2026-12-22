"""deploy/install-units.sh renders the user units for the box they run on (#449)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "deploy" / "install-units.sh"
RETIRING = {"diablo-remind.service"}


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
        for unit in list((ROOT / "deploy").glob("*.service")) + list((ROOT / "deploy").glob("*.timer")):
            text = unit.read_text()
            if unit.name not in RETIRING:
                self.assertNotIn("Projects/diablo", text, unit.name)
            self.assertNotRegex(text, r"\b100\.\d+\.\d+\.\d+|\b192\.168\.", unit.name)

    def test_every_install_script_renders_its_units(self):
        for script in (ROOT / "deploy").glob("*-install.sh"):
            text = script.read_text()
            self.assertNotRegex(text, r'cp "\$repo/deploy/[^"]*\.(service|timer)"', script.name)

    def test_the_checkout_this_script_is_in_is_the_default(self):
        done = self.run_script("--print", "diablo-ears")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"WorkingDirectory={ROOT}\n", done.stdout)
        self.assertIn(f"ExecStart={ROOT}/.venv-voice/bin/python -m voice.ears run", done.stdout)
        self.assertNotIn("@REPO@", done.stdout)

    def test_local_env_names_the_checkout(self):
        self.local_env.write_text('DIABLO_HUB_URL=http://100.64.0.1:8755\nexport DIABLO_REPO_DIR="~/src/diablo"\n')
        done = self.run_script("--print", "diablo-presence.service", "diablo-stt.service", "diablo-kokoro")
        self.assertEqual(done.returncode, 0, done.stderr)
        repo = f"{self.home}/src/diablo"
        self.assertIn(f"ExecStartPre={repo}/deploy/wait-for-wayland.sh 60", done.stdout)
        self.assertIn(f"ExecStart=/usr/bin/qs -p {repo}/presence", done.stdout)
        self.assertIn(f"exec {repo}/.venv-stt/bin/python -m voice.stt_server", done.stdout)
        self.assertIn(f"ExecStart={repo}/.venv-voice/bin/python -m voice.kokoro_server 8769", done.stdout)

    def test_the_environment_wins_over_local_env(self):
        self.local_env.write_text("DIABLO_REPO_DIR=/srv/other\n")
        done = self.run_script("--print", "diablo-stagehand.service", DIABLO_REPO_DIR="/srv/diablo/")
        self.assertIn("ExecStart=/srv/diablo/deploy/stagehand.sh\n", done.stdout)

    def test_a_relative_checkout_is_refused(self):
        done = self.run_script("--print", "diablo-ears", DIABLO_REPO_DIR="src/diablo")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("absolute", done.stderr)

    def test_a_path_sed_would_mangle_is_refused(self):
        for repo in ("/srv/a&b/diablo", "/srv/a\\b/diablo", "/srv/a#b/diablo"):
            done = self.run_script("--print", "diablo-stt.service", DIABLO_REPO_DIR=repo)
            self.assertEqual(done.returncode, 1, repo)
            self.assertIn("cannot take", done.stderr)
            self.assertEqual(done.stdout, "")

    def test_an_unknown_unit_is_refused_before_anything_is_written(self):
        done = self.run_script("diablo-ears", "diablo-nothing")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no deploy/diablo-nothing.service", done.stderr)
        self.assertFalse((self.home / ".config" / "systemd" / "user" / "diablo-ears.service").exists())
        self.assertFalse(self.calls.exists())

    def test_the_hub_unit_is_left_to_hub_install(self):
        done = self.run_script("--print", "diablo-hub.service")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("hub-install.sh", done.stderr)
        listed = self.run_script("--list").stdout.split()
        self.assertNotIn("diablo-hub.service", listed)
        self.assertIn("diablo-ears.service", listed)
        self.assertIn("diablo-people-scan.timer", listed)

    def test_install_writes_the_unit_and_reloads(self):
        done = self.run_script("--enable", "--restart", "diablo-stt", DIABLO_REPO_DIR="/srv/diablo")
        self.assertEqual(done.returncode, 0, done.stderr)
        unit = (self.home / ".config" / "systemd" / "user" / "diablo-stt.service").read_text()
        self.assertIn("WorkingDirectory=/srv/diablo\n", unit)
        self.assertTrue(unit.endswith("WantedBy=graphical-session.target\n"))
        self.assertEqual(self.calls.read_text().splitlines(),
                         ["--user daemon-reload", "--user enable -q diablo-stt.service", "--user restart diablo-stt.service"])

    def test_a_rendered_unit_is_the_template_with_only_the_placeholders_filled(self):
        for name in ("diablo-ears.service", "diablo-kokoro.service", "diablo-presence.service", "diablo-stt.service"):
            done = self.run_script("--print", name, DIABLO_REPO_DIR="/srv/diablo")
            template = (ROOT / "deploy" / name).read_text()
            self.assertEqual(done.stdout, template.replace("@REPO@", "/srv/diablo"), name)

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


class DesktopConfigTest(unittest.TestCase):
    def run_python(self, code, **env):
        base = {"HOME": tempfile.gettempdir(), "PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**base, **env},
                              cwd=ROOT, timeout=20)

    def test_the_hub_address_comes_from_local_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            local_env = Path(tmp) / "local.env"
            local_env.write_text("DIABLO_HUB_URL=http://100.64.0.1:8755\nDIABLO_GVOICE_DIR=~/src/gvoice\n")
            done = self.run_python(
                "from voice import config; c = config.load_config(); print(c['hub_url']); print(config.gvoice_dir())",
                HOME=tmp, DIABLO_LOCAL_ENV=str(local_env))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.split(), ["http://100.64.0.1:8755", f"{tmp}/src/gvoice"])

    def test_without_local_env_no_box_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = self.run_python(
                "from voice import config; print(repr(config.load_config()['hub_url'])); print(config.gvoice_dir())",
                HOME=tmp, DIABLO_LOCAL_ENV=str(Path(tmp) / "none.env"))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.split(), ["''", f"{tmp}/Projects/voice"])
            self.assertIn("DIABLO_HUB_URL", done.stderr)

    def test_the_run_scripts_take_the_app_id_from_the_environment_or_local_env(self):
        for script in (ROOT / "app" / "scripts" / "run.sh", ROOT / "watch" / "scripts" / "run.sh"):
            lines = script.read_text().splitlines()
            start = lines.index("app_id() {")
            block = "\n".join(lines[start:start + 7])
            self.assertTrue(block.endswith('PKG="${PKG:-com.marcusrosado.diablo.next}"'), script)
            with tempfile.TemporaryDirectory() as tmp:
                local_env = Path(tmp) / "local.env"
                run = ["bash", "-c", f"set -euo pipefail\n{block}\necho \"$PKG\""]
                base = {"HOME": tmp, "PATH": "/usr/bin:/bin"}
                found = [subprocess.run(run, capture_output=True, text=True, env={**base, **env}, timeout=10).stdout.strip()
                         for env in ({}, {"DIABLO_APP_ID": "com.example.one"})]
                local_env.write_text('export DIABLO_APP_ID="com.example.two"\n')
                found.append(subprocess.run(run, capture_output=True, text=True, env={**base, "DIABLO_LOCAL_ENV": str(local_env)},
                                            timeout=10).stdout.strip())
                self.assertEqual(found, ["com.marcusrosado.diablo.next", "com.example.one", "com.example.two"], script)

    def test_the_ears_eyes_and_hands_name_the_owner_from_local_env(self):
        code = ("from voice import ears, eyes, hands; "
                "print(ears.AWAY_QUESTION['away']['instructions']); print(eyes.LOOKS['proud'])")
        done = self.run_python(code, DIABLO_OWNER_NAME="Alex", DIABLO_LOCAL_ENV="/nonexistent/local.env")
        if done.returncode and "ModuleNotFoundError" in done.stderr:
            self.skipTest(done.stderr.strip().splitlines()[-1])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Is Alex telling Diablo", done.stdout)
        self.assertIn("praise for Alex", done.stdout)

    def test_the_presence_feed_reads_the_hub_from_local_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            local_env = Path(tmp) / "local.env"
            local_env.write_text("DIABLO_HUB_URL=http://100.64.0.2:8755\n")
            code = ("import importlib.util; spec = importlib.util.spec_from_file_location('busy', 'presence/busy.py'); "
                    "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); print(m.config()['hub_url'])")
            done = self.run_python(code, HOME=tmp, DIABLO_LOCAL_ENV=str(local_env), XDG_CONFIG_HOME=tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "http://100.64.0.2:8755")


if __name__ == "__main__":
    unittest.main()
