"""AWG is optional for Ubuntu updates; its health has an independent status."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "lib/maintenance_task.sh").read_text()
MENU = (ROOT / "lib/maintenance.sh").read_text()
AWG_FUNCTIONS = (
    "awg_is_installed() {" +
    SCRIPT.split("awg_is_installed() {", 1)[1].split(
        "# Determine the kernel selected", 1
    )[0]
).replace("/etc/amnezia/amneziawg/awg0.conf", '"$AWG_CONF"')


class OptionalAWGHealthTests(unittest.TestCase):
    def run_guard(self, config_exists, enabled, active):
        with tempfile.TemporaryDirectory() as td:
            conf = Path(td) / "awg0.conf"
            if config_exists:
                conf.write_text("[Interface]\nPrivateKey = test\n")
            script = (
                f"AWG_CONF={str(conf)!r}\n"
                f"ENABLED={'yes' if enabled else 'no'}\n"
                f"ACTIVE={'yes' if active else 'no'}\n"
                "systemctl() {\n"
                '  if [[ "$1" == is-enabled ]]; then [[ "$ENABLED" == yes ]];\n'
                '  elif [[ "$1" == is-active ]]; then [[ "$ACTIVE" == yes ]];\n'
                "  else return 1; fi\n"
                "}\n"
                "ip() { return 1; }\n"
                + AWG_FUNCTIONS +
                '\nif awg_is_installed; then echo INSTALLED; else echo "NOT INSTALLED"; fi\n'
            )
            result = subprocess.run(
                ["bash", "-c", script], capture_output=True, text=True, timeout=5
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_missing_awg_skips_check(self):
        self.assertEqual(self.run_guard(False, False, False), "NOT INSTALLED")

    def test_leftover_config_not_treated_as_installed(self):
        self.assertEqual(self.run_guard(True, False, False), "NOT INSTALLED")

    def test_enabled_but_stopped_awg_is_checked(self):
        self.assertEqual(self.run_guard(True, True, False), "INSTALLED")

    def test_active_awg_is_checked(self):
        self.assertEqual(self.run_guard(True, False, True), "INSTALLED")

    def test_apt_success_separate_from_vpn_health(self):
        self.assertIn("echo 'APT_STATUS: SUCCESS'", SCRIPT)
        self.assertIn("echo 'AWG_HEALTH: NOT INSTALLED'", SCRIPT)
        self.assertIn("echo 'AWG_HEALTH: FAILED'", SCRIPT)
        self.assertIn("echo 'AWG_HEALTH: OK'", SCRIPT)
        self.assertIn('if [[ "$awg_healthy" != yes ]]; then', SCRIPT)
        self.assertIn("notify awg failed", SCRIPT)
        self.assertNotIn('notify apt failed "APT succeeded', SCRIPT)

    def test_menu_differentiates_setup_and_apt(self):
        self.assertIn("warn 'APT setup failed. Update was not started.'", MENU)
        self.assertIn("ok 'APT update'", MENU)
        self.assertIn("grep '^AWG_HEALTH:'", MENU)
        self.assertIn("info 'AmneziaWG: Not installed'", MENU)
        self.assertIn("ok 'AmneziaWG: Healthy'", MENU)
        self.assertIn("warn 'AmneziaWG: Health check failed'", MENU)
        self.assertIn("Health status unavailable", MENU)


if __name__ == "__main__":
    unittest.main()
