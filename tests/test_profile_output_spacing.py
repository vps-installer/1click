"""Profile output uses one standard title, blank lines, and matching footer."""
import importlib.util
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("profile_manager", ROOT / "lib/profile_manager.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)

AWG_CONF = """[Interface]
PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
Address = 10.88.32.3/32
DNS = 10.88.32.1
MTU = 1280
Jc = 5
Jmin = 48
Jmax = 195
S1 = 86
S2 = 81
S3 = 38
S4 = 21
H1 = 1456
H2 = 7890
H3 = 123456
H4 = 987654
HeaderProtectionKey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=
ContentPaddingAddition = 13-49

[Peer]
PublicKey = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=
Endpoint = 203.0.113.5:42428
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25
"""

QR = "   \n  \x1b[40;37;1m██\x1b[0m  \n   \n"


class ProfileOutputSpacingTests(unittest.TestCase):
    def assert_section(self, text, title, name="Moto", family="IPv4"):
        header = f"--- {title} {family}: {name} ---"
        footer = f"--- END {title} ---"
        self.assertIn(f"\n{header}\n\n", text)
        self.assertIn(f"\n\n{footer}\n\n", text)
        self.assertNotIn("Saved at:", text)
        self.assertNotIn("Scannable PNG saved:", text)
        self.assertNotIn("QR payload:", text)
        self.assertNotIn("Profile viewing finished", text)

    def test_single_awg_formats(self):
        titles = {
            "details": "CONNECTION SETTINGS",
            "text": "AWG CONFIG",
            "qr": "QR CODE",
            "vpnuri": "AMNEZIAVPN LINK",
            "yaml": "YAML",
        }
        for output, title in titles.items():
            with self.subTest(format=output):
                with TemporaryDirectory() as td:
                    directory = Path(td)
                    (directory / "Moto.conf").write_text(AWG_CONF)
                    with patch.object(pm, "AWG_FILES", directory), \
                         patch.object(pm, "save_awg_vpn_uri", return_value=("vpn://test", directory / "Moto.vpnuri")), \
                         patch.object(pm, "save_client_qr_png", return_value=directory / "Moto.png") as png, \
                         patch.object(pm, "command", return_value=QR):
                        capture = StringIO()
                        with redirect_stdout(capture):
                            pm.get_profile("awg", "Moto", output)
                    text = capture.getvalue()
                    self.assertTrue(text.startswith("\n--- " + title), repr(text[:100]))
                    self.assert_section(text, title)
                    self.assertTrue(text.endswith(f"--- END {title} ---\n\n"))
                    if output == "qr":
                        png.assert_called_once()
                        self.assertIn(QR, text)
                    elif output == "vpnuri":
                        self.assertIn("\nvpn://test\n", text)
                    elif output == "yaml":
                        self.assertIn("\n- name: \"Moto\"\n", text)

    def test_single_xray_formats(self):
        titles = {
            "details": "CONNECTION SETTINGS",
            "text": "VLESS LINK",
            "qr": "QR CODE",
            "yaml": "YAML",
        }
        for output, title in titles.items():
            with self.subTest(format=output):
                with TemporaryDirectory() as td:
                    conf = Path(td) / "config.json"
                    conf.write_text(json.dumps({}))
                    with patch.object(pm, "XRAY", conf), \
                         patch.object(pm, "xray_link", return_value="vless://test"), \
                         patch.object(pm, "xray_yaml", return_value="- name: Moto\n"), \
                         patch.object(pm, "connection_details", side_effect=lambda *a: print("details")), \
                         patch.object(pm, "save_client_qr_png", return_value=Path(td) / "Moto.png"), \
                         patch.object(pm, "command", return_value=QR):
                        capture = StringIO()
                        with redirect_stdout(capture):
                            pm.get_profile("xray", "Moto", output)
                    text = capture.getvalue()
                    self.assertTrue(text.startswith("\n--- " + title), repr(text[:100]))
                    self.assert_section(text, title)
                    self.assertTrue(text.endswith(f"--- END {title} ---\n\n"))
                    if output == "qr":
                        self.assertIn(QR, text)
                    if output == "text":
                        self.assertIn("\nvless://test\n", text)

    def test_combined_formats_get_independent_sections(self):
        with TemporaryDirectory() as td:
            directory = Path(td)
            (directory / "Moto.conf").write_text(AWG_CONF)
            with patch.object(pm, "AWG_FILES", directory), \
                 patch.object(pm, "save_client_qr_png", return_value=directory / "Moto.png"), \
                 patch.object(pm, "command", return_value=QR):
                capture = StringIO()
                with redirect_stdout(capture):
                    pm.get_profile("awg", "Moto", "all")
            text = capture.getvalue()
            for title in ("YAML", "CONNECTION SETTINGS", "AWG CONFIG", "QR CODE"):
                self.assertEqual(text.count(f"--- {title} IPv4: Moto ---"), 1)
                self.assert_section(text, title)

    def test_ipv6_title_uses_selected_address_family(self):
        capture = StringIO()
        with redirect_stdout(capture):
            pm.render_profile_section("YAML", "Moto", "ipv6", "- name: Moto\n")
        self.assertEqual(
            capture.getvalue(),
            "\n--- YAML IPv6: Moto ---\n\n- name: Moto\n\n--- END YAML ---\n\n",
        )

    def test_qr_quiet_zone_preserved(self):
        capture = StringIO()
        with redirect_stdout(capture):
            pm.render_profile_section("QR CODE", "Moto", "ipv4", QR)
        self.assertIn("\n\n" + QR + "\n--- END QR CODE ---\n", capture.getvalue())


if __name__ == "__main__":
    unittest.main()
