"""The deploy scripts find the hub and standby boxes in local.env, never in the repo (#447)."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_SH = ROOT / "deploy" / "env.sh"
SCRIPTS = (
    "deploy/ship-hub.sh",
    "deploy/ship-standby.sh",
    "deploy/rotate-hub-token.sh",
    "deploy/door-up.sh",
    "reminders/deploy/install.sh",
)
FLEET = "hubbox hub t3; sparebox Standby t3; deskbox desktop t3 wake=00:11:22:33:44:55"


class DeployHostsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.local_env = self.home / "local.env"

    def tearDown(self):
        self.tmp.cleanup()

    def host(self, key, role, before="", **env):
        base = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "DIABLO_LOCAL_ENV": str(self.local_env)}
        return subprocess.run(
            ["sh", "-c", f'{before}. "{ENV_SH}"; diablo_host {key} {role}'],
            capture_output=True, text=True, env={**base, **env}, timeout=20,
        )

    def test_the_fleet_names_each_box_by_its_role(self):
        self.local_env.write_text(f'DIABLO_FLEET="{FLEET}"\n')
        self.assertEqual(self.host("DIABLO_PI", "hub").stdout, "hubbox")
        self.assertEqual(self.host("DIABLO_STANDBY", "standby").stdout, "sparebox")

    def test_a_role_counts_anywhere_in_the_entry(self):
        self.local_env.write_text('DIABLO_FLEET="deskbox desktop t3; sparebox t3 build standby"\n')
        self.assertEqual(self.host("DIABLO_STANDBY", "standby").stdout, "sparebox")

    def test_the_single_box_key_wins_over_the_fleet(self):
        self.local_env.write_text(f'DIABLO_FLEET="{FLEET}"\nDIABLO_PI=otherhub\n')
        self.assertEqual(self.host("DIABLO_PI", "hub").stdout, "otherhub")
        self.assertEqual(self.host("DIABLO_PI", "hub", DIABLO_PI="envhub").stdout, "envhub")

    def test_a_value_the_script_sourced_counts_without_export(self):
        other = self.home / "elsewhere.env"
        other.write_text("DIABLO_STANDBY=sourcedbox\n")
        done = self.host("DIABLO_STANDBY", "standby", before=f'. "{other}"; ')
        self.assertEqual(done.stdout, "sourcedbox", done.stderr)

    def test_no_box_is_an_error_that_names_the_key(self):
        done = self.host("DIABLO_STANDBY", "standby")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertIn("DIABLO_STANDBY", done.stderr)
        self.assertIn("standby", done.stderr)

    def test_no_deploy_script_falls_back_to_a_box_name(self):
        for name in SCRIPTS:
            text = (ROOT / name).read_text()
            self.assertNotRegex(text, r"(DIABLO_[A-Z_]+|\$\{1):-[a-z][a-z0-9.-]*\}", name)
            self.assertNotRegex(text, r"http://[a-z][a-z0-9-]*:8755", name)

    def test_door_up_takes_the_hub_bind_when_no_url_is_set(self):
        text = (ROOT / "deploy" / "door-up.sh").read_text()
        self.assertTrue(re.search(r"DIABLO_HUB_BIND:\+http://\$DIABLO_HUB_BIND:8755", text))


if __name__ == "__main__":
    unittest.main()
