"""Temporary Unicode labels apply only to exported client presentation."""
import importlib.util
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("profile_manager", ROOT / "lib/profile_manager.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)
from test_awg_yaml import PROFILE

DISPLAY = "Evolution 🇩🇪 / Berlin"


class UnicodeExportTests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(pm.validate_display_name(DISPLAY), DISPLAY)
        self.assertEqual(pm.validate_display_name("Cafe\u0301"), "Café")
        for value in ("", " surrounding ", "A\nB", "A\x1bB", "A\u200bB",
                      "a" * 65, "🇩🇪" * 33):
            with self.subTest(value=repr(value)):
                with self.assertRaises(ValueError):
                    pm.validate_display_name(value)

    def test_awg_yaml_unicode(self):
        result = pm.awg_yaml(PROFILE, "Moto", display_name=DISPLAY)
        self.assertIn('name: "Evolution 🇩🇪 / Berlin"', result)
        self.assertNotIn('name: "Moto"', result)

    def test_awg_qr_only_changes_header(self):
        with TemporaryDirectory() as td:
            client = Path(td) / "Moto.conf"
            client.write_text(PROFILE)
            with patch.object(pm, "AWG_FILES", Path(td)), \
                 patch.object(pm, "save_client_qr_png") as save, \
                 patch.object(pm, "command", return_value="QR\n") as qr:
                buf = StringIO()
                with redirect_stdout(buf):
                    pm.get_profile("awg", "Moto", "qr", display_name=DISPLAY)
            self.assertIn(f"--- QR CODE IPv4: {DISPLAY} ---", buf.getvalue())
            save.assert_not_called()
            self.assertEqual(qr.call_args.args[-1], pm.compact_awg_qr_payload(PROFILE))
            self.assertEqual(client.read_text(), PROFILE)

    def test_awg_vpnuri_custom_does_not_replace_saved_file(self):
        with TemporaryDirectory() as td:
            directory = Path(td)
            (directory / "Moto.conf").write_text(PROFILE)
            original = directory / "Moto.vpnuri"
            original.write_text("vpn://original\n")
            with patch.object(pm, "AWG_FILES", directory), \
                 patch.object(pm, "save_awg_vpn_uri") as saved, \
                 patch.object(pm, "command", return_value=""):
                buf = StringIO()
                with redirect_stdout(buf):
                    pm.get_profile("awg", "Moto", "vpnuri", display_name=DISPLAY)
            saved.assert_not_called()
            self.assertEqual(original.read_text(), "vpn://original\n")
            self.assertIn(f"--- AMNEZIAVPN LINK IPv4: {DISPLAY} ---", buf.getvalue())
            from test_awg_vpn_uri import decode
            url = next(line for line in buf.getvalue().splitlines() if line.startswith("vpn://"))
            self.assertEqual(decode(url)["description"], DISPLAY)

    def test_xray_export_url_fragment_and_qr(self):
        conf = {"inbounds": [{
            "protocol": "vless", "port": 443, "listen": "203.0.113.1",
            "settings": {"clients": [{"email": "Moto", "id": "00000000-0000-4000-8000-000000000001"}]},
            "streamSettings": {
                "network": "xhttp", "security": "reality",
                "realitySettings": {"privateKey": "placeholder", "serverNames": ["example.org"],
                                    "shortIds": ["abcdef12"]},
                "xhttpSettings": {"path": "/xhttp"}
            }
        }]}
        with TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_text(json.dumps(conf))
            with patch.object(pm, "XRAY", path), \
                 patch.object(pm, "command", return_value="PublicKey: " + "A" * 43):
                url = pm.xray_link(conf, "Moto", display_name=DISPLAY)
                self.assertEqual(unquote(urlsplit(url).fragment), DISPLAY)
                yml = pm.xray_yaml(conf, "Moto", display_name=DISPLAY)
                self.assertIn('name: "Evolution 🇩🇪 / Berlin"', yml)
            with patch.object(pm, "XRAY", path), \
                 patch.object(pm, "xray_link", return_value=url), \
                 patch.object(pm, "command", return_value="QR\n") as cmd, \
                 patch.object(pm, "save_client_qr_png") as saved:
                buf = StringIO()
                with redirect_stdout(buf):
                    pm.get_profile("xray", "Moto", "qr", display_name=DISPLAY)
            saved.assert_not_called()
            self.assertEqual(cmd.call_args.args[-1], url)
            self.assertIn(f"--- QR CODE IPv4: {DISPLAY} ---", buf.getvalue())

    def test_default_name_still_keeps_existing_format(self):
        self.assertEqual(pm.validate_display_name("Moto"), "Moto")
        with TemporaryDirectory() as td:
            directory = Path(td)
            (directory / "Moto.conf").write_text(PROFILE)
            with patch.object(pm, "AWG_FILES", directory), \
                 patch.object(pm, "save_awg_vpn_uri", return_value=("vpn://original", directory / "Moto.vpnuri")) as save:
                with redirect_stdout(StringIO()):
                    pm.get_profile("awg", "Moto", "vpnuri", display_name="Moto")
            save.assert_called_once_with("Moto", "ipv4", PROFILE)


if __name__ == "__main__":
    unittest.main()
