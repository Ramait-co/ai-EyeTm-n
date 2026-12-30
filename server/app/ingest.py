from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from .conflicts import detect_ip_conflicts, observations_from_devices
from .db import Alert, ArpObservation, Collector, Device, IpConflict, utcnow
from .oui import lookup_vendor, normalize_mac
from .seed import clear_demo

PLACEHOLDER_MAC = "00:00:00:00:00:00"


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return utcnow()
    return utcnow()


def ingest_report(session: Session, report: dict[str, Any]) -> dict[str, Any]:
    collector_id = str(report.get("collector_id") or "").strip()
    if not collector_id:
        raise ValueError("collector_id is required")

    clear_demo(session)

    collector = session.get(Collector, collector_id)
    now = utcnow()
    if collector is None:
        collector = Collector(id=collector_id, name=report.get("collector_name") or collector_id)
        session.add(collector)

    collector.name = report.get("collector_name") or collector.name
    collector.site = report.get("site") or collector.site
    collector.status = "online"
    collector.hostname = report.get("hostname") or collector.hostname
    collector.version = report.get("version") or collector.version
    if report.get("subnets") is not None:
        collector.subnets_json = json.dumps(report.get("subnets") or [], ensure_ascii=False)
    if report.get("vlans") is not None:
        collector.vlans_json = json.dumps(report.get("vlans") or [], ensure_ascii=False)
    collector.is_demo = False
    collector.last_seen = now
    collector.last_scan_at = _parse_dt(report.get("scanned_at"))
    collector.scan_requested = False

    upserted = 0
    seen_keys: set[tuple[str, str]] = set()
    for item in report.get("devices") or []:
        ip = str(item.get("ip") or "").strip()
        mac = normalize_mac(item.get("mac"))
        if not ip or not mac:
            continue
        if mac != PLACEHOLDER_MAC:
            session.query(Device).filter(
                Device.ip == ip,
                Device.mac == PLACEHOLDER_MAC,
                Device.is_demo.is_(False),
            ).delete()
        device = (
            session.query(Device)
            .filter(Device.ip == ip, Device.mac == mac, Device.is_demo.is_(False))
            .one_or_none()
        )
        if device is None:
            device = Device(ip=ip, mac=mac, first_seen=now, is_demo=False)
            session.add(device)
        seen_keys.add((ip, mac))
        device.vendor = item.get("vendor") or lookup_vendor(mac, device.vendor)
        device.hostname = item.get("hostname") or device.hostname
        device.device_type = item.get("device_type") or device.device_type or "Unknown"
        device.vlan = item.get("vlan") if item.get("vlan") is not None else device.vlan
        device.health_status = item.get("health_status") or device.health_status
        device.latency_ms = item.get("latency_ms") if item.get("latency_ms") is not None else device.latency_ms
        device.packet_loss = item.get("packet_loss") if item.get("packet_loss") is not None else device.packet_loss
        device.snmp_sysname = item.get("snmp_sysname") or device.snmp_sysname
        device.snmp_sysdescr = item.get("snmp_sysdescr") or device.snmp_sysdescr
        device.switch_port = item.get("switch_port") or device.switch_port
        if item.get("open_ports") is not None:
            device.open_ports = json.dumps(item.get("open_ports") or [])
        device.collector_id = collector_id
        device.last_seen = _parse_dt(item.get("last_seen") or report.get("scanned_at"))
        if device.zabbix_status is None:
            device.zabbix_status = "pending"
        upserted += 1

    stale = (
        session.query(Device)
        .filter(Device.collector_id == collector_id, Device.is_demo.is_(False))
        .all()
    )
    for device in stale:
        if (device.ip, device.mac) not in seen_keys:
            device.health_status = "offline"
            device.packet_loss = 100

    session.query(ArpObservation).filter(
        ArpObservation.collector_id == collector_id, ArpObservation.is_demo.is_(False)
    ).delete()
    observations = [
        item
        for item in (report.get("arp_observations") or [])
        if normalize_mac(item.get("mac")) not in {"", PLACEHOLDER_MAC}
    ]
    devices = [
        item
        for item in (report.get("devices") or [])
        if normalize_mac(item.get("mac")) not in {"", PLACEHOLDER_MAC}
    ]
    observations.extend(observations_from_devices(devices))
    for item in report.get("arp_observations") or []:
        ip = str(item.get("ip") or "").strip()
        mac = normalize_mac(item.get("mac"))
        if not ip or not mac or mac == PLACEHOLDER_MAC:
            continue
        session.add(
            ArpObservation(
                ip=ip,
                mac=mac,
                vendor=item.get("vendor") or lookup_vendor(mac),
                hostname=item.get("hostname"),
                switch_port=item.get("switch_port"),
                source=item.get("source") or "arp",
                collector_id=collector_id,
                is_demo=False,
                seen_at=_parse_dt(item.get("seen_at") or report.get("scanned_at")),
            )
        )

    detected = detect_ip_conflicts(observations)
    _sync_conflicts(session, detected, is_demo=False)
    session.commit()
    return {
        "ok": True,
        "collector_id": collector_id,
        "devices_upserted": upserted,
        "conflicts": len(detected),
    }


def _claim_macs(claims: list[dict[str, Any]] | str | None) -> tuple[str, ...]:
    if isinstance(claims, str):
        try:
            claims = json.loads(claims or "[]")
        except json.JSONDecodeError:
            claims = []
    macs = []
    for claim in claims or []:
        mac = normalize_mac(claim.get("mac") if isinstance(claim, dict) else None)
        if mac:
            macs.append(mac)
    return tuple(sorted(set(macs)))


def _sync_conflicts(session: Session, detected: list[dict[str, Any]], is_demo: bool) -> None:
    now = utcnow()
    active_ips = {item["ip"] for item in detected}
    existing = session.query(IpConflict).filter(IpConflict.is_demo.is_(is_demo)).all()
    by_ip = {row.ip: row for row in existing if row.status == "active"}
    resolved_by_ip: dict[str, IpConflict] = {}
    for row in existing:
        if row.status != "resolved":
            continue
        current = resolved_by_ip.get(row.ip)
        if current is None or (row.resolved_at or row.last_seen) >= (current.resolved_at or current.last_seen):
            resolved_by_ip[row.ip] = row

    for item in detected:
        row = by_ip.get(item["ip"])
        claims_json = json.dumps(item["claims"], ensure_ascii=False)
        incoming_macs = _claim_macs(item["claims"])
        if row is None:
            resolved = resolved_by_ip.get(item["ip"])
            if resolved is not None and _claim_macs(resolved.claims_json) == incoming_macs:
                resolved.last_seen = now
                resolved.claims_json = claims_json
                continue
            session.add(
                IpConflict(
                    ip=item["ip"],
                    status="active",
                    claims_json=claims_json,
                    is_demo=is_demo,
                    first_seen=now,
                    last_seen=now,
                )
            )
            session.add(
                Alert(
                    severity="critical",
                    title=f"تعارض IP فعال روی {item['ip']}",
                    message="بیش از یک MAC برای این آدرس در جدول ARP یا موجودی دیده شد.",
                    device_ip=item["ip"],
                    is_demo=is_demo,
                    created_at=now,
                )
            )
        else:
            row.claims_json = claims_json
            row.last_seen = now
            row.status = "active"

    for row in existing:
        if row.status == "active" and row.ip not in active_ips:
            row.status = "resolved"
            row.resolved_at = now
