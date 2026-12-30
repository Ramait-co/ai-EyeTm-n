"""Best-effort SNMP fingerprinting via snmpget/snmpwalk if installed."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from .oui import normalize_mac


def _snmp_args(
    version: str,
    community: str,
    v3_user: str | None = None,
    v3_auth: str | None = None,
    v3_priv: str | None = None,
) -> list[str]:
    if str(version) in {"3", "v3"}:
        if not v3_user:
            return []
        args = ["-v", "3", "-u", v3_user]
        if v3_priv:
            args += ["-l", "authPriv", "-a", "SHA", "-A", v3_auth or "", "-x", "AES", "-X", v3_priv]
        elif v3_auth:
            args += ["-l", "authNoPriv", "-a", "SHA", "-A", v3_auth]
        else:
            args += ["-l", "noAuthNoPriv"]
        return args
    snmp_version = "1" if str(version) in {"1", "v1"} else "2c"
    return ["-v", snmp_version, "-c", community]


def _snmpget(
    ip: str,
    community: str,
    oid: str,
    version: str = "2c",
    v3_user: str | None = None,
    v3_auth: str | None = None,
    v3_priv: str | None = None,
) -> str | None:
    binary = shutil.which("snmpget")
    auth = _snmp_args(version, community, v3_user, v3_auth, v3_priv)
    if not binary or not auth:
        return None
    try:
        output = subprocess.check_output(
            [binary, *auth, "-t", "1", "-r", "0", "-Ovq", ip, oid],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    value = output.strip().strip('"')
    return value or None


def fingerprint(
    ip: str,
    community: str = "public",
    version: str = "2c",
    v3_user: str | None = None,
    v3_auth: str | None = None,
    v3_priv: str | None = None,
) -> dict[str, Any]:
    kwargs = {"v3_user": v3_user, "v3_auth": v3_auth, "v3_priv": v3_priv}
    sysdescr = _snmpget(ip, community, "1.3.6.1.2.1.1.1.0", version, **kwargs)
    sysname = _snmpget(ip, community, "1.3.6.1.2.1.1.5.0", version, **kwargs)
    uptime = _snmpget(ip, community, "1.3.6.1.2.1.1.3.0", version, **kwargs)
    return {"sysdescr": sysdescr, "sysname": sysname, "uptime": uptime}


def _parse_mac(raw: str) -> str:
    value = raw.strip().strip('"')
    if value.lower().startswith("hex-string:"):
        value = value.split(":", 1)[1]
    return normalize_mac(value.replace(" ", "").replace("-", ":"))


def walk_arp_table(
    ip: str,
    community: str = "public",
    version: str = "2c",
    v3_user: str | None = None,
    v3_auth: str | None = None,
    v3_priv: str | None = None,
) -> list[dict[str, str]]:
    """Read ipNetToMediaPhysAddress from a switch or router."""
    binary = shutil.which("snmpwalk")
    auth = _snmp_args(version, community, v3_user, v3_auth, v3_priv)
    if not binary or not auth:
        return []
    try:
        output = subprocess.check_output(
            [binary, *auth, "-t", "1", "-r", "0", "-Oqn", ip, "1.3.6.1.2.1.4.22.1.2"],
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
        oid = parts[0]
        mac_raw = " ".join(parts[1:])
        octets = oid.split(".")[-4:]
        if len(octets) != 4:
            continue
        host_ip = ".".join(octets)
        mac = _parse_mac(mac_raw)
        if not mac:
            continue
        observations.append({"ip": host_ip, "mac": mac, "source": "switch-arp", "switch_ip": ip})
    return observations
