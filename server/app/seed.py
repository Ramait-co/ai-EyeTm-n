from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .config import DEMO_PATH
from .db import Alert, ArpObservation, Collector, Device, IpConflict, utcnow
from .oui import lookup_vendor, normalize_mac


def load_demo(path: Path | None = None) -> dict:
    target = path or DEMO_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def seed_demo_if_needed(session: Session) -> bool:
    live_collectors = session.query(Collector).filter(Collector.is_demo.is_(False)).count()
    if live_collectors:
        return False
    existing_demo = session.query(Device).filter(Device.is_demo.is_(True)).count()
    if existing_demo:
        return True
    seed_demo(session)
    return True


def seed_demo(session: Session, path: Path | None = None) -> None:
    payload = load_demo(path)
    now = utcnow()

    session.query(Alert).filter(Alert.is_demo.is_(True)).delete()
    session.query(IpConflict).filter(IpConflict.is_demo.is_(True)).delete()
    session.query(ArpObservation).filter(ArpObservation.is_demo.is_(True)).delete()
    session.query(Device).filter(Device.is_demo.is_(True)).delete()
    session.query(Collector).filter(Collector.is_demo.is_(True)).delete()

    for item in payload.get("collectors", []):
        session.add(
            Collector(
                id=item["id"],
                name=item["name"],
                site=item.get("site") or payload.get("site") or "",
                status=item.get("status") or "online",
                hostname=item.get("hostname"),
                version=item.get("version"),
                subnets_json=json.dumps(item.get("subnets") or [], ensure_ascii=False),
                vlans_json=json.dumps(item.get("vlans") or [], ensure_ascii=False),
                snmp_version=item.get("snmp_version") or "2c",
                snmp_community="********" if item.get("snmp_community_set") else None,
                is_demo=True,
                last_seen=now - timedelta(minutes=int(item.get("last_seen_offset_min") or 1)),
                last_scan_at=now - timedelta(minutes=int(item.get("last_scan_offset_min") or 4)),
            )
        )

    collector_id = (payload.get("collectors") or [{}])[0].get("id")
    for item in payload.get("devices", []):
        mac = normalize_mac(item["mac"])
        last_seen = now - timedelta(minutes=int(item.get("last_seen_offset_min") or 1))
        session.add(
            Device(
                ip=item["ip"],
                mac=mac,
                vendor=item.get("vendor") or lookup_vendor(mac),
                hostname=item.get("hostname"),
                device_type=item.get("device_type") or "Unknown",
                vlan=item.get("vlan"),
                health_status=item.get("health_status") or "unknown",
                latency_ms=item.get("latency_ms"),
                packet_loss=item.get("packet_loss"),
                zabbix_status=item.get("zabbix_status") or "pending",
                zabbix_hostid=item.get("zabbix_hostid"),
                snmp_sysname=item.get("snmp_sysname"),
                snmp_sysdescr=item.get("snmp_sysdescr"),
                switch_port=item.get("switch_port"),
                open_ports=json.dumps(item.get("open_ports") or []),
                collector_id=collector_id,
                is_demo=True,
                first_seen=now - timedelta(days=12),
                last_seen=last_seen,
            )
        )

    for item in payload.get("arp_observations", []):
        session.add(
            ArpObservation(
                ip=item["ip"],
                mac=normalize_mac(item["mac"]),
                vendor=item.get("vendor"),
                hostname=item.get("hostname"),
                switch_port=item.get("switch_port"),
                source=item.get("source") or "arp",
                collector_id=collector_id,
                is_demo=True,
                seen_at=now - timedelta(minutes=int(item.get("seen_offset_min") or 1)),
            )
        )

    for item in payload.get("conflicts", []):
        session.add(
            IpConflict(
                ip=item["ip"],
                status=item.get("status") or "active",
                notes=item.get("notes"),
                claims_json=json.dumps(item.get("claims") or [], ensure_ascii=False),
                is_demo=True,
                first_seen=now - timedelta(minutes=int(item.get("first_seen_offset_min") or 30)),
                last_seen=now - timedelta(minutes=int(item.get("last_seen_offset_min") or 1)),
            )
        )

    for item in payload.get("alerts", []):
        session.add(
            Alert(
                severity=item.get("severity") or "info",
                title=item["title"],
                message=item["message"],
                device_ip=item.get("device_ip"),
                is_demo=True,
                created_at=now - timedelta(minutes=int(item.get("offset_min") or 1)),
            )
        )

    session.commit()


def clear_demo(session: Session) -> None:
    session.query(Alert).filter(Alert.is_demo.is_(True)).delete()
    session.query(IpConflict).filter(IpConflict.is_demo.is_(True)).delete()
    session.query(ArpObservation).filter(ArpObservation.is_demo.is_(True)).delete()
    session.query(Device).filter(Device.is_demo.is_(True)).delete()
    session.query(Collector).filter(Collector.is_demo.is_(True)).delete()
    session.commit()
