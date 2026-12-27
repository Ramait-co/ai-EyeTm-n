from __future__ import annotations

from collections import defaultdict
from typing import Any

from .oui import lookup_vendor, normalize_mac


def detect_ip_conflicts(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for raw in observations:
        ip = str(raw.get("ip") or "").strip()
        mac = normalize_mac(raw.get("mac"))
        if not ip or not mac:
            continue
        grouped[ip][mac] = {
            "mac": mac,
            "vendor": raw.get("vendor") or lookup_vendor(mac),
            "hostname": raw.get("hostname"),
            "switch_port": raw.get("switch_port"),
            "source": raw.get("source") or "arp",
        }
    conflicts = []
    for ip, macs in grouped.items():
        if len(macs) > 1:
            conflicts.append({"ip": ip, "claims": list(macs.values()), "status": "active"})
    return conflicts
