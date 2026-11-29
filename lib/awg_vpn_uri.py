#!/usr/bin/env python3
"""Build AmneziaVPN vpn:// links for AmneziaWG clients without Go.

Format compatible with the open-source awg-vpn-uri converter (MIT).
"""
import base64
import ipaddress
import json
import re
import struct
import zlib

EXTRAS = ("Jc", "Jmin", "Jmax", "S1", "S2", "S3", "S4", "H1", "H2", "H3", "H4",
          "I1", "I2", "I3", "I4", "I5", "HeaderProtectionKey",
          "ContentPaddingAddition", "RekeyAfterTime", "RekeyTimeout",
          "RejectAfterTime", "KeepaliveTimeout", "MaxHandshakeAttempts")


def make_vpn_uri(config: str, description: str) -> str:
    fields = {}
    sections = []
    for line in config.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            sections.append(line)
            continue
        if "=" not in line:
            raise ValueError("Invalid AmneziaWG client configuration line")
        key, value = (part.strip() for part in line.split("=", 1))
        if not key or not value or key in fields:
            raise ValueError("Empty or duplicate AWG directive")
        fields[key] = value
    if sections != ["[Interface]", "[Peer]"]:
        raise ValueError("Expected one [Interface] and one [Peer]")
    for key in ("PrivateKey", "PublicKey", "Address", "Endpoint", "DNS"):
        if not fields.get(key):
            raise ValueError("Missing AWG directive: " + key)
    m = re.fullmatch(r"\[([^\]]+)\]:(\d+)|([^:\s]+):(\d+)", fields["Endpoint"])
    if not m:
        raise ValueError("Invalid AWG endpoint")
    host = m.group(1) or m.group(3)
    port = int(m.group(2) or m.group(4))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid AWG endpoint port")
    dns_values = [v.strip() for v in fields["DNS"].split(",") if v.strip()]
    if not dns_values or any(v != "10.88.32.1" for v in dns_values):
        raise ValueError("AWG DNS must be 10.88.32.1; refusing public DNS fallback")
    allowed = [v.strip() for v in fields.get("AllowedIPs", "0.0.0.0/0, ::/0").split(",") if v.strip()]
    if not allowed:
        raise ValueError("Missing AllowedIPs")
    for item in allowed:
        ipaddress.ip_network(item, strict=False)
    client = {
        "config": config.strip(), "hostName": host, "port": port,
        "client_ip": fields["Address"].split(",")[0].strip(),
        "client_priv_key": fields["PrivateKey"],
        "server_pub_key": fields["PublicKey"], "allowed_ips": allowed,
    }
    for source, target in (("PresharedKey", "psk_key"), ("MTU", "mtu"),
                           ("PersistentKeepalive", "persistent_keep_alive")):
        if fields.get(source):
            client[target] = fields[source]
    for key in EXTRAS:
        if fields.get(key):
            client[key] = fields[key]

    if any(fields.get(k) for k in ("HeaderProtectionKey", "ContentPaddingAddition",
                                   "RekeyAfterTime", "RekeyTimeout",
                                   "RejectAfterTime", "KeepaliveTimeout",
                                   "MaxHandshakeAttempts")):
        version = "3"
    elif any(fields.get(k) for k in ("S3", "S4", "I1")):
        version = "2"
    else:
        version = ""
    awg = {
        "isThirdPartyConfig": True,
        "last_config": json.dumps(client, separators=(",", ":"), ensure_ascii=False),
        "port": str(port), "transport_proto": "udp",
    }
    if version:
        awg["protocol_version"] = version
    payload = {
        "containers": [{"awg": awg, "container": "amnezia-awg"}],
        "defaultContainer": "amnezia-awg", "description": description,
        "dns1": "10.88.32.1", "dns2": "10.88.32.1", "hostName": host,
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    compressed = struct.pack(">I", len(raw)) + zlib.compress(raw, 9)
    return "vpn://" + base64.urlsafe_b64encode(compressed).rstrip(b"=").decode("ascii")
