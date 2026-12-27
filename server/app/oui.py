"""Compact OUI vendor lookup for common factory and enterprise hardware."""

from __future__ import annotations

OUI_VENDORS: dict[str, str] = {
    "00:1B:54": "Cisco",
    "00:1A:2B": "Cisco",
    "00:1C:0E": "Cisco",
    "F4:CF:E2": "Cisco",
    "00:0C:29": "VMware",
    "00:50:56": "VMware",
    "00:05:69": "VMware",
    "48:8F:5A": "MikroTik",
    "D4:CA:6D": "MikroTik",
    "6C:3B:6B": "MikroTik",
    "94:57:A5": "HPE",
    "3C:D9:2B": "HPE",
    "9C:B6:54": "HPE",
    "B4:B5:2F": "HP",
    "00:1E:0B": "HP",
    "00:21:5A": "HP",
    "00:00:48": "Epson",
    "AC:64:17": "Siemens",
    "00:1B:1B": "Siemens",
    "00:0E:8C": "Siemens",
    "00:80:F4": "Schneider Electric",
    "00:00:BC": "Allen-Bradley",
    "00:1D:9C": "Allen-Bradley",
    "F4:8C:EB": "HPE",
}


def normalize_mac(mac: str | None) -> str:
    if not mac:
        return ""
    hex_only = "".join(ch for ch in mac.upper() if ch in "0123456789ABCDEF")
    if len(hex_only) != 12:
        return mac.upper()
    return ":".join(hex_only[i : i + 2] for i in range(0, 12, 2))


def lookup_vendor(mac: str | None, fallback: str | None = None) -> str:
    normalized = normalize_mac(mac)
    if len(normalized) >= 8:
        prefix = normalized[:8]
        if prefix in OUI_VENDORS:
            return OUI_VENDORS[prefix]
    return fallback or "Unknown"
