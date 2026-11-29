"""AWG Mihomo YAML export must preserve client credentials and obfuscation."""
import importlib.util
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("profile_manager", ROOT / "lib/profile_manager.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)

PROFILE = """[Interface]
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


class AWGYamlTests(unittest.TestCase):
    def test_exact_yaml(self):
        expected = [
            '- name: "Moto"',
            '  type: wireguard',
            '  server: "203.0.113.5"',
            '  port: 42428',
            '  ip: "10.88.32.3"',
            '  private-key: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="',
            '  public-key: "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC="',
            '  allowed-ips: ["0.0.0.0/0", "::/0"]',
            '  persistent-keepalive: 25',
            '  udp: true',
            '  mtu: 1280',
            '  remote-dns-resolve: true',
            '  dns: ["10.88.32.1"]',
            '  amnezia-wg-option:',
            '    version: 3',
            '    jc: 5',
            '    jmin: 48',
            '    jmax: 195',
            '    s1: 86',
            '    s2: 81',
            '    s3: 38',
            '    s4: 21',
            '    h1: 1456',
            '    h2: 7890',
            '    h3: 123456',
            '    h4: 987654',
            '    header-protection-key: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="',
            '    content-padding-addition: "13-49"',
        ]
        result = pm.awg_yaml(PROFILE, "Moto")
        self.assertEqual(result.splitlines(), expected)
        self.assertTrue(result.endswith("\n"))
        self.assertNotIn("8.8.8.8", result)
        self.assertNotIn("1.0.0.1", result)
        self.assertNotIn("  ipv6:", result)

    def test_ipv6_endpoint_keeps_ipv4_tunnel_address(self):
        config = PROFILE.replace("203.0.113.5:42428", "[2001:db8::5]:42428")
        result = pm.awg_yaml(config, "Moto", "ipv6")
        self.assertIn('- name: "Moto-IPv6"\n', result)
        self.assertIn('  server: "2001:db8::5"\n', result)
        self.assertIn('  ip: "10.88.32.3"\n', result)
        self.assertNotIn("  ipv6:", result)

    def test_reject_public_dns(self):
        with self.assertRaisesRegex(RuntimeError, "non-local AWG DNS"):
            pm.awg_yaml(PROFILE.replace("DNS = 10.88.32.1", "DNS = 8.8.8.8"), "Moto")

    def test_profile_get_yaml(self):
        with tempfile.TemporaryDirectory() as td:
            client = Path(td) / "Moto.conf"
            client.write_text(PROFILE)
            with patch.object(pm, "AWG_FILES", Path(td)):
                with redirect_stdout(StringIO()) as capture:
                    pm.get_profile("awg", "Moto", "yaml", "ipv4")
            out = capture.getvalue()
            self.assertIn("--- YAML PROXY: Moto ---", out)
            self.assertIn("    header-protection-key:", out)
            self.assertIn("--- END YAML ---", out)


if __name__ == "__main__":
    unittest.main()
