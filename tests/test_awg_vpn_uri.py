#!/usr/bin/env python3
"""Regression tests for AmneziaVPN link encoding and strict AWG DNS."""
import base64
import json
import struct
import unittest
import zlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from awg_vpn_uri import make_vpn_uri


CONFIG = """[Interface]
PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
Address = 10.88.32.2/32
DNS = 10.88.32.1
MTU = 1280
Jc = 5
Jmin = 48
Jmax = 195
S1 = 86
S2 = 81
S3 = 38
S4 = 21
H1 = 174280740
H2 = 481413684
H3 = 778947160
H4 = 1093706844
HeaderProtectionKey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=
ContentPaddingAddition = 13-49

[Peer]
PublicKey = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=
Endpoint = 203.0.113.1:42428
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25
"""


def decode(uri):
    assert uri.startswith("vpn://")
    encoded = uri[6:]
    packed = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    size = struct.unpack(">I", packed[:4])[0]
    raw = zlib.decompress(packed[4:])
    assert size == len(raw)
    return json.loads(raw)


class VPNURITest(unittest.TestCase):
    def test_awg3_and_dns(self):
        data = decode(make_vpn_uri(CONFIG, "Phone"))
        self.assertEqual(data["dns1"], "10.88.32.1")
        self.assertEqual(data["dns2"], "10.88.32.1")
        self.assertEqual(data["description"], "Phone")
        self.assertEqual(data["defaultContainer"], "amnezia-awg")
        awg = data["containers"][0]["awg"]
        self.assertEqual(awg["protocol_version"], "3")
        self.assertEqual(awg["port"], "42428")
        last = json.loads(awg["last_config"])
        self.assertEqual(last["HeaderProtectionKey"], "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=")
        self.assertEqual(last["ContentPaddingAddition"], "13-49")
        self.assertEqual(last["client_ip"], "10.88.32.2/32")
        self.assertEqual(last["allowed_ips"], ["0.0.0.0/0", "::/0"])

    def test_ipv6_endpoint(self):
        data = decode(make_vpn_uri(CONFIG.replace("203.0.113.1:42428", "[2001:db8::1]:42428"), "IPv6"))
        self.assertEqual(data["hostName"], "2001:db8::1")

    def test_reject_public_dns(self):
        with self.assertRaises(ValueError):
            make_vpn_uri(CONFIG.replace("DNS = 10.88.32.1", "DNS = 1.0.0.1"), "Bad")

    def test_reject_mixed_dns(self):
        with self.assertRaises(ValueError):
            make_vpn_uri(CONFIG.replace("DNS = 10.88.32.1", "DNS = 10.88.32.1, 1.0.0.1"), "Bad")


if __name__ == "__main__":
    unittest.main()
