"""Best-effort SNMP fingerprinting via snmpget/snmpwalk if installed."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any


def _snmpget(ip: str, community: str, oid: str, version: str = "2c") -> str | None:
    binary = shutil.which("snmpget")
    if not binary:
        return None
    try:
        output = subprocess.check_output(
            [binary, "-v", version, "-c", community, "-t", "1", "-r", "0", "-Ovq", ip, oid],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    value = output.strip().strip('"')
    return value or None


def fingerprint(ip: str, community: str = "public", version: str = "2c") -> dict[str, Any]:
    sysdescr = _snmpget(ip, community, "1.3.6.1.2.1.1.1.0", version)
    sysname = _snmpget(ip, community, "1.3.6.1.2.1.1.5.0", version)
    uptime = _snmpget(ip, community, "1.3.6.1.2.1.1.3.0", version)
    return {"sysdescr": sysdescr, "sysname": sysname, "uptime": uptime}


def walk_arp_table(ip: str, community: str = "public", version: str = "2c") -> list[dict[str, str]]:
    """Read ipNetToMediaPhysAddress from a switch or router."""
    binary = shutil.which("snmpwalk")
    if not binary:
        return []
    try:
        output = subprocess.check_output(
            [binary, "-v", version, "-c", community, "-t", "1", "-r", "0", "-Oqn", ip, "1.3.6.1.2.1.4.22.1.2"],
            text=True,
            timeout=12,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return []
    observations = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        oid, mac_raw = parts[0], parts[-1]
        octets = oid.split(".")[-4:]
        if len(octets) != 4:
            continue
        host_ip = ".".join(octets)
        hex_mac = mac_raw.replace(":", "").replace(" ", "")
        observations.append({"ip": host_ip, "mac": mac_raw, "source": "switch-arp", "switch_ip": ip})
    return observations
