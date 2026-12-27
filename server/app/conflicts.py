"""IP conflict detection from ARP, switch tables, and device inventory."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .oui import lookup_vendor, normalize_mac


def detect_ip_conflicts(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return conflicts where more than one MAC claims the same IP.

    Each observation should include at least ``ip`` and ``mac``. Optional keys:
    vendor, hostname, switch_port, source, seen_at.
    """
    grouped: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    for raw in observations:
        ip = str(raw.get("ip") or "").strip()
        mac = normalize_mac(raw.get("mac"))
        if not ip or not mac:
            continue
        existing = grouped[ip].get(mac, {})
        grouped[ip][mac] = {
            "mac": mac,
            "vendor": raw.get("vendor") or existing.get("vendor") or lookup_vendor(mac),
            "hostname": raw.get("hostname") or existing.get("hostname"),
            "switch_port": raw.get("switch_port") or existing.get("switch_port"),
            "source": raw.get("source") or existing.get("source") or "arp",
            "seen_at": raw.get("seen_at") or existing.get("seen_at"),
        }

    conflicts: list[dict[str, Any]] = []
    for ip, macs in grouped.items():
        if len(macs) < 2:
            continue
        claims = sorted(macs.values(), key=lambda item: item["mac"])
        conflicts.append(
            {
                "ip": ip,
                "mac_count": len(claims),
                "claims": claims,
                "status": "active",
            }
        )
    conflicts.sort(key=lambda item: item["ip"])
    return conflicts


def observations_from_devices(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    observations = []
    for device in devices:
        if device.get("ip") and device.get("mac"):
            observations.append(
                {
                    "ip": device["ip"],
                    "mac": device["mac"],
                    "vendor": device.get("vendor"),
                    "hostname": device.get("hostname"),
                    "switch_port": device.get("switch_port"),
                    "source": "inventory",
                    "seen_at": device.get("last_seen"),
                }
            )
    return observations
