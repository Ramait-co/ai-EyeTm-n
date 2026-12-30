"""Factory site collector: discover, check health, detect IP conflicts, report."""

from __future__ import annotations

import json
import os
import socket
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from dotenv import load_dotenv

from .conflicts import detect_ip_conflicts
from .discovery import discover
from .snmp import fingerprint, walk_arp_table

load_dotenv()

CENTRAL_SERVER_URL = os.getenv("CENTRAL_SERVER_URL", "http://127.0.0.1:8000").rstrip("/")
COLLECTOR_TOKEN = os.getenv("COLLECTOR_TOKEN", "")
COLLECTOR_ID = os.getenv("COLLECTOR_ID", socket.gethostname())
COLLECTOR_NAME = os.getenv("COLLECTOR_NAME", f"کلکتور {socket.gethostname()}")
SITE_NAME = os.getenv("SITE_NAME", "سایت کارخانه")
TARGET_SUBNETS = [item.strip() for item in os.getenv("TARGET_SUBNETS", "10.20.10.0/24").split(",") if item.strip()]
SNMP_COMMUNITY = os.getenv("SNMP_COMMUNITY", "public")
SNMP_VERSION = os.getenv("SNMP_VERSION", "2c")
SNMP_V3_USER = os.getenv("SNMP_V3_USER", "")
SNMP_V3_AUTH = os.getenv("SNMP_V3_AUTH", "")
SNMP_V3_PRIV = os.getenv("SNMP_V3_PRIV", "")
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "120"))
VERSION = "1.0.0"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {COLLECTOR_TOKEN}", "Content-Type": "application/json"}


def fetch_config() -> dict[str, Any]:
    try:
        response = httpx.get(
            f"{CENTRAL_SERVER_URL}/api/collector/config",
            params={"collector_id": COLLECTOR_ID},
            headers=headers(),
            timeout=15,
        )
        if response.status_code == 200:
            return response.json()
    except httpx.HTTPError:
        pass
    return {}


def run_scan(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    subnets = config.get("subnets") or TARGET_SUBNETS
    community = config.get("snmp_community") or SNMP_COMMUNITY
    version = config.get("snmp_version") or SNMP_VERSION
    v3_user = config.get("snmp_v3_user") or SNMP_V3_USER or None
    v3_auth = config.get("snmp_v3_auth") or SNMP_V3_AUTH or None
    v3_priv = config.get("snmp_v3_priv") or SNMP_V3_PRIV or None
    snmp_kwargs = {
        "community": community,
        "version": version,
        "v3_user": v3_user,
        "v3_auth": v3_auth,
        "v3_priv": v3_priv,
    }

    def snmp_lookup(ip: str) -> dict[str, Any]:
        return fingerprint(ip, **snmp_kwargs)

    devices, observations = discover(subnets, snmp_lookup=snmp_lookup)

    switch_like = [d for d in devices if d.get("device_type") in {"Switch", "Router"}]
    for switch in switch_like:
        observations.extend(walk_arp_table(switch["ip"], **snmp_kwargs))

    conflicts = detect_ip_conflicts(observations)
    return {
        "collector_id": COLLECTOR_ID,
        "collector_name": COLLECTOR_NAME,
        "site": SITE_NAME,
        "hostname": socket.gethostname(),
        "version": VERSION,
        "scanned_at": utcnow(),
        "subnets": subnets,
        "devices": devices,
        "arp_observations": observations,
        "conflicts": conflicts,
    }


def push_report(report: dict[str, Any]) -> dict[str, Any]:
    response = httpx.post(
        f"{CENTRAL_SERVER_URL}/api/collector/report",
        headers=headers(),
        json=report,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def loop() -> None:
    if not COLLECTOR_TOKEN:
        raise SystemExit("COLLECTOR_TOKEN is required")
    while True:
        config = fetch_config()
        report = run_scan(config)
        try:
            result = push_report(report)
            print(json.dumps({"pushed": True, "result": result, "devices": len(report["devices"])}, ensure_ascii=False))
        except httpx.HTTPError as exc:
            print(json.dumps({"pushed": False, "error": str(exc)}, ensure_ascii=False))
        interval = 15 if config.get("scan_requested") else SCAN_INTERVAL
        time.sleep(max(15, interval))


if __name__ == "__main__":
    if os.getenv("COLLECTOR_ONCE") == "1":
        print(json.dumps(run_scan(fetch_config()), ensure_ascii=False, indent=2))
    else:
        loop()
