"""Post-reboot health checks must wait for delayed systemd units."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "lib/maintenance_task.sh").read_text()
MENU = (ROOT / "lib/maintenance.sh").read_text()
BOOT = SCRIPT.split("  boot-check)\n", 1)[1].split("\n    ;;\n", 1)[0]


class BootHealthRetryTests(unittest.TestCase):
    def simulate(self, ready_after, awg_installed=False):
        with tempfile.TemporaryDirectory() as folder:
            flag = Path(folder) / "reboot-pending"
            flag.write_text("pending")
            body = BOOT.replace("/var/lib/vps-maintenance/reboot-pending", str(flag))
            body = body.replace("boot_check_attempts=40", "boot_check_attempts=3")
            body = body.replace("boot_check_interval=3", "boot_check_interval=0")
            body = body.replace("/usr/local/etc/xray/config.json",
                                str(Path(folder) / "xray.json"))
            script = (
                "set -Eeuo pipefail\n"
                "calls=0\n"
                f"ready_after={ready_after}\n"
                f"awg_installed={'yes' if awg_installed else 'no'}\n"
                'hostname() { echo mock-host; }\n'
                'sleep() { :; }\n'
                'notify() { printf "NOTIFY:%s:%s\\n" "$1" "$2"; }\n'
                'awg_is_installed() { [[ "$awg_installed" == yes ]]; }\n'
                'check_awg_health() { (( calls >= ready_after * 3 )); }\n'
                'systemctl() {\n'
                '  if [[ "$1" == is-active ]]; then\n'
                '    calls=$((calls+1))\n'
                '    (( calls > (ready_after - 1) * (awg_installed == "yes" ? 5 : 2) ))\n'
                '  else return 1; fi\n'
                '}\n'
                + body + "\n"
            )
            p = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True, timeout=5)
            return p, flag.exists()

    def test_waits_until_ssh_is_active(self):
        result, pending = self.simulate(2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BOOT_HEALTH: OK", result.stdout)
        self.assertIn("NOTIFY:boot:healthy", result.stdout)
        self.assertFalse(pending)

    def test_unhealthy_services_are_reported_after_timeout(self):
        result, pending = self.simulate(99)
        self.assertEqual(result.returncode, 1)
        self.assertIn("BOOT_HEALTH: FAILED after 3 attempts", result.stderr)
        self.assertIn("NOTIFY:boot:failed", result.stdout)
        self.assertTrue(pending)

    def test_service_timeout_allows_retries(self):
        self.assertIn("TimeoutStartSec=3min", MENU)
        self.assertIn("boot_check_attempts=40", SCRIPT)
        self.assertIn("boot_check_interval=3", SCRIPT)
        self.assertIn("if awg_is_installed; then", BOOT)


if __name__ == "__main__":
    unittest.main()
