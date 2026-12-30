from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import COOKIE_NAME, is_public_path, request_dashboard_token, tokens_match
from .config import DEMO_MODE, STATIC_DIR
from .db import Alert, Collector, Device, IpConflict, SessionLocal, get_session, init_db
from .ingest import ingest_report
from .seed import seed_demo_if_needed
from .settings_store import (
    DEFAULT_TEMPLATES,
    collector_token,
    dashboard_token,
    ensure_defaults,
    get_setting,
    set_setting,
    zabbix_settings,
)
from .zabbix import ZabbixClient, ZabbixError, sanitize_hostname, validate_zabbix_url

app = FastAPI(title="AI IT-Man", version="1.0.0")


class ZabbixSettingsIn(BaseModel):
    url: str = ""
    token: str | None = None
    default_hostgroup: str = "Discovered hosts"
    templates: dict[str, str] = Field(default_factory=dict)


class CollectorConfigIn(BaseModel):
    name: str | None = None
    site: str | None = None
    subnets: list[str] | None = None
    vlans: list[dict[str, Any]] | None = None
    snmp_version: str | None = None
    snmp_community: str | None = None
    snmp_v3_user: str | None = None
    snmp_v3_auth: str | None = None
    snmp_v3_priv: str | None = None


class ResolveIn(BaseModel):
    notes: str | None = None


class LoginIn(BaseModel):
    token: str = ""


def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def live_mode(session: Session) -> bool:
    if DEMO_MODE == "on":
        return False
    if DEMO_MODE == "off":
        return True
    return session.query(Collector).filter(Collector.is_demo.is_(False)).count() > 0


def device_query(session: Session):
    query = session.query(Device)
    if live_mode(session):
        return query.filter(Device.is_demo.is_(False))
    return query.filter(Device.is_demo.is_(True))


def conflict_query(session: Session):
    query = session.query(IpConflict)
    if live_mode(session):
        return query.filter(IpConflict.is_demo.is_(False))
    return query.filter(IpConflict.is_demo.is_(True))


def collector_query(session: Session):
    query = session.query(Collector)
    if live_mode(session):
        return query.filter(Collector.is_demo.is_(False))
    return query.filter(Collector.is_demo.is_(True))


def alert_query(session: Session):
    query = session.query(Alert)
    if live_mode(session):
        return query.filter(Alert.is_demo.is_(False))
    return query.filter(Alert.is_demo.is_(True))


def serialize_device(device: Device) -> dict[str, Any]:
    try:
        ports = json.loads(device.open_ports or "[]")
    except json.JSONDecodeError:
        ports = []
    return {
        "id": device.id,
        "ip": device.ip,
        "mac": device.mac,
        "vendor": device.vendor,
        "hostname": device.hostname,
        "device_type": device.device_type,
        "vlan": device.vlan,
        "health_status": device.health_status,
        "latency_ms": device.latency_ms,
        "packet_loss": device.packet_loss,
        "zabbix_status": device.zabbix_status,
        "zabbix_hostid": device.zabbix_hostid,
        "snmp_sysname": device.snmp_sysname,
        "snmp_sysdescr": device.snmp_sysdescr,
        "switch_port": device.switch_port,
        "open_ports": ports,
        "collector_id": device.collector_id,
        "is_demo": device.is_demo,
        "first_seen": iso(device.first_seen),
        "last_seen": iso(device.last_seen),
    }


def serialize_conflict(row: IpConflict) -> dict[str, Any]:
    try:
        claims = json.loads(row.claims_json or "[]")
    except json.JSONDecodeError:
        claims = []
    return {
        "id": row.id,
        "ip": row.ip,
        "status": row.status,
        "notes": row.notes,
        "claims": claims,
        "mac_count": len(claims),
        "is_demo": row.is_demo,
        "first_seen": iso(row.first_seen),
        "last_seen": iso(row.last_seen),
        "resolved_at": iso(row.resolved_at),
    }


def serialize_collector(row: Collector) -> dict[str, Any]:
    try:
        subnets = json.loads(row.subnets_json or "[]")
    except json.JSONDecodeError:
        subnets = []
    try:
        vlans = json.loads(row.vlans_json or "[]")
    except json.JSONDecodeError:
        vlans = []
    return {
        "id": row.id,
        "name": row.name,
        "site": row.site,
        "status": row.status,
        "hostname": row.hostname,
        "version": row.version,
        "subnets": subnets,
        "vlans": vlans,
        "snmp_version": row.snmp_version,
        "snmp_community_set": bool(row.snmp_community),
        "snmp_v3_user": row.snmp_v3_user,
        "scan_requested": row.scan_requested,
        "is_demo": row.is_demo,
        "last_seen": iso(row.last_seen),
        "last_scan_at": iso(row.last_scan_at),
    }


def serialize_alert(row: Alert) -> dict[str, Any]:
    return {
        "id": row.id,
        "severity": row.severity,
        "title": row.title,
        "message": row.message,
        "device_ip": row.device_ip,
        "is_demo": row.is_demo,
        "created_at": iso(row.created_at),
    }


def require_collector_token(session: Session, authorization: str | None) -> None:
    expected = collector_token(session)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="توکن کلکتور لازم است.")
    provided = authorization.removeprefix("Bearer ").strip()
    if not tokens_match(provided, expected):
        raise HTTPException(status_code=401, detail="توکن کلکتور نامعتبر است.")


def zabbix_client(session: Session) -> ZabbixClient:
    settings = zabbix_settings(session, include_secret=True)
    if not settings["url"] or not settings.get("token"):
        raise HTTPException(status_code=400, detail="ابتدا آدرس و توکن زبیکس را در تنظیمات وارد کنید.")
    try:
        validate_zabbix_url(settings["url"])
    except ZabbixError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ZabbixClient(settings["url"], settings["token"])


def sync_device(session: Session, device: Device, client: ZabbixClient | None, simulate: bool) -> dict[str, Any]:
    hostname = sanitize_hostname(device.hostname or device.snmp_sysname or "", device.ip)
    if simulate or client is None:
        if device.zabbix_status == "synced" and device.zabbix_hostid:
            return {"id": device.id, "ip": device.ip, "action": "exists", "hostid": device.zabbix_hostid, "simulated": True}
        device.zabbix_status = "synced"
        device.zabbix_hostid = device.zabbix_hostid or f"sim-{device.id}"
        return {"id": device.id, "ip": device.ip, "action": "created", "hostid": device.zabbix_hostid, "simulated": True}

    existing = client.find_host(hostname, device.ip)
    if existing:
        device.zabbix_status = "synced"
        device.zabbix_hostid = str(existing.get("hostid"))
        return {"id": device.id, "ip": device.ip, "action": "exists", "hostid": device.zabbix_hostid, "simulated": False}

    settings = zabbix_settings(session)
    groupid = client.ensure_hostgroup(settings["default_hostgroup"])
    template_name = (settings.get("templates") or {}).get(device.device_type) or DEFAULT_TEMPLATES.get(device.device_type)
    templateid = client.template_id_by_name(template_name) if template_name else None
    collector = session.get(Collector, device.collector_id) if device.collector_id else None
    hostid = client.create_host(
        hostname=hostname,
        visible_name=device.hostname or hostname,
        ip=device.ip,
        groupid=groupid,
        templateid=templateid,
        device_type=device.device_type,
        snmp_community=(collector.snmp_community if collector and collector.snmp_community else "public"),
        snmp_version=(collector.snmp_version if collector and collector.snmp_version else "2c"),
        snmp_v3_user=(collector.snmp_v3_user if collector else None),
        snmp_v3_auth=(collector.snmp_v3_auth if collector else None),
        snmp_v3_priv=(collector.snmp_v3_priv if collector else None),
    )
    device.zabbix_status = "synced"
    device.zabbix_hostid = hostid
    return {"id": device.id, "ip": device.ip, "action": "created", "hostid": hostid, "simulated": False}


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    session = SessionLocal()
    try:
        ensure_defaults(session)
        if DEMO_MODE != "off":
            seed_demo_if_needed(session)
    finally:
        session.close()


@app.middleware("http")
async def require_dashboard_auth(request: Request, call_next):
    path = request.url.path
    if is_public_path(path):
        return await call_next(request)
    session = SessionLocal()
    try:
        expected = dashboard_token(session)
    finally:
        session.close()
    if not tokens_match(request_dashboard_token(request), expected):
        return JSONResponse({"detail": "ورود به داشبورد لازم است."}, status_code=401)
    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "ai-it-man"}


@app.get("/api/session")
def session_status(request: Request, session: Session = Depends(db_session)) -> dict[str, bool]:
    return {"authenticated": tokens_match(request_dashboard_token(request), dashboard_token(session))}


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response, session: Session = Depends(db_session)) -> dict[str, bool]:
    if not tokens_match(body.token.strip(), dashboard_token(session)):
        raise HTTPException(status_code=401, detail="توکن داشبورد نادرست است.")
    response.set_cookie(
        COOKIE_NAME,
        body.token.strip(),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=12 * 60 * 60,
        path="/",
    )
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/mode")
def mode(session: Session = Depends(db_session)) -> dict[str, Any]:
    demo = not live_mode(session)
    return {
        "demo": demo,
        "site": "کارخانه نمونه آیریک" if demo else None,
        "label": "حالت نمونه — کارخانه نمونه آیریک" if demo else "حالت عملیاتی",
        "zabbix_configured": zabbix_settings(session)["configured"],
    }


@app.get("/api/overview")
def overview(session: Session = Depends(db_session)) -> dict[str, Any]:
    devices = device_query(session).all()
    conflicts = conflict_query(session).filter(IpConflict.status == "active").all()
    alerts = alert_query(session).order_by(Alert.created_at.desc()).limit(8).all()
    collectors = collector_query(session).all()
    total = len(devices)
    online = sum(1 for d in devices if d.health_status == "online")
    offline = sum(1 for d in devices if d.health_status == "offline")
    degraded = sum(1 for d in devices if d.health_status == "degraded")
    synced = sum(1 for d in devices if d.zabbix_status == "synced")
    pending = sum(1 for d in devices if d.zabbix_status == "pending")
    coverage = round((synced / total) * 100, 1) if total else 0.0
    by_type: dict[str, int] = {}
    for device in devices:
        by_type[device.device_type] = by_type.get(device.device_type, 0) + 1
    return {
        "demo": not live_mode(session),
        "kpis": {
            "devices": total,
            "online": online,
            "offline": offline,
            "degraded": degraded,
            "conflicts": len(conflicts),
            "zabbix_synced": synced,
            "zabbix_pending": pending,
            "zabbix_coverage": coverage,
            "collectors": len(collectors),
            "collectors_online": sum(1 for c in collectors if c.status == "online"),
        },
        "by_type": by_type,
        "alerts": [serialize_alert(a) for a in alerts],
        "conflicts": [serialize_conflict(c) for c in conflicts],
    }


@app.get("/api/devices")
def list_devices(
    q: str = "",
    device_type: str = "",
    status: str = "",
    vlan: str = "",
    zabbix: str = "",
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    rows = device_query(session).all()
    needle = q.strip().lower()
    filtered = []
    for device in rows:
        if needle:
            blob = " ".join(
                str(x or "")
                for x in [device.ip, device.mac, device.hostname, device.vendor, device.device_type, device.snmp_sysname]
            ).lower()
            if needle not in blob:
                continue
        if device_type and device.device_type != device_type:
            continue
        if status and device.health_status != status:
            continue
        if vlan and str(device.vlan or "") != vlan:
            continue
        if zabbix and device.zabbix_status != zabbix:
            continue
        filtered.append(device)
    filtered.sort(key=lambda d: tuple(int(p) if p.isdigit() else 0 for p in d.ip.split(".")))
    return {"items": [serialize_device(d) for d in filtered], "total": len(filtered)}


@app.get("/api/devices/{device_id}")
def get_device(device_id: int, session: Session = Depends(db_session)) -> dict[str, Any]:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="تجهیز پیدا نشد.")
    return serialize_device(device)


@app.post("/api/devices/{device_id}/sync")
def sync_one(device_id: int, session: Session = Depends(db_session)) -> dict[str, Any]:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="تجهیز پیدا نشد.")
    settings = zabbix_settings(session, include_secret=True)
    simulate = not settings["configured"] or device.is_demo
    client = None if simulate else zabbix_client(session)
    try:
        result = sync_device(session, device, client, simulate=simulate)
        session.commit()
        return result
    except ZabbixError as exc:
        device.zabbix_status = "error"
        session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/devices/sync-all")
def sync_all(session: Session = Depends(db_session)) -> dict[str, Any]:
    devices = device_query(session).filter(Device.zabbix_status != "skipped").all()
    settings = zabbix_settings(session, include_secret=True)
    simulate = (not settings["configured"]) or (not live_mode(session))
    client = None if simulate else zabbix_client(session)
    results = []
    errors = []
    for device in devices:
        try:
            results.append(sync_device(session, device, client, simulate=simulate))
        except ZabbixError as exc:
            device.zabbix_status = "error"
            errors.append({"id": device.id, "ip": device.ip, "error": str(exc)})
    session.commit()
    return {
        "ok": not errors,
        "simulated": simulate,
        "created": sum(1 for r in results if r["action"] == "created"),
        "exists": sum(1 for r in results if r["action"] == "exists"),
        "errors": errors,
        "results": results,
    }


@app.get("/api/conflicts")
def list_conflicts(status: str = "", session: Session = Depends(db_session)) -> dict[str, Any]:
    query = conflict_query(session)
    if status:
        query = query.filter(IpConflict.status == status)
    rows = query.order_by(IpConflict.last_seen.desc()).all()
    return {"items": [serialize_conflict(r) for r in rows], "total": len(rows)}


@app.post("/api/conflicts/{conflict_id}/resolve")
def resolve_conflict(conflict_id: int, body: ResolveIn, session: Session = Depends(db_session)) -> dict[str, Any]:
    row = session.get(IpConflict, conflict_id)
    if row is None:
        raise HTTPException(status_code=404, detail="تعارض پیدا نشد.")
    row.status = "resolved"
    row.resolved_at = datetime.now(row.last_seen.tzinfo) if row.last_seen.tzinfo else datetime.utcnow()
    if body.notes:
        row.notes = body.notes
    session.commit()
    return serialize_conflict(row)


@app.get("/api/alerts")
def list_alerts(session: Session = Depends(db_session)) -> dict[str, Any]:
    rows = alert_query(session).order_by(Alert.created_at.desc()).limit(50).all()
    return {"items": [serialize_alert(r) for r in rows]}


@app.get("/api/zabbix")
def get_zabbix(session: Session = Depends(db_session)) -> dict[str, Any]:
    settings = zabbix_settings(session)
    settings["demo"] = not live_mode(session)
    return settings


@app.put("/api/zabbix")
def put_zabbix(body: ZabbixSettingsIn, session: Session = Depends(db_session)) -> dict[str, Any]:
    url = body.url.strip()
    if url:
        try:
            validate_zabbix_url(url)
        except ZabbixError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    set_setting(session, "zabbix_url", url)
    if body.token:
        set_setting(session, "zabbix_token", body.token.strip())
    set_setting(session, "zabbix_hostgroup", body.default_hostgroup.strip() or "Discovered hosts")
    templates = dict(DEFAULT_TEMPLATES)
    templates.update({k: v for k, v in (body.templates or {}).items() if v})
    set_setting(session, "zabbix_templates", json.dumps(templates, ensure_ascii=False))
    session.commit()
    return zabbix_settings(session)


@app.post("/api/zabbix/test")
def test_zabbix(session: Session = Depends(db_session)) -> dict[str, Any]:
    settings = zabbix_settings(session, include_secret=True)
    if not settings["configured"]:
        return {
            "ok": True,
            "simulated": True,
            "version": "demo",
            "message": "زبیکس هنوز پیکربندی نشده است. در حالت نمونه، اتصال شبیه‌سازی می‌شود.",
        }
    try:
        client = zabbix_client(session)
        result = client.test_connection()
        result["simulated"] = False
        result["message"] = f"اتصال برقرار شد. نسخه API: {result['version']}"
        return result
    except ZabbixError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/zabbix/preview")
def preview_zabbix(session: Session = Depends(db_session)) -> dict[str, Any]:
    devices = device_query(session).filter(Device.zabbix_status != "skipped").all()
    settings = zabbix_settings(session, include_secret=True)
    simulate = (not settings["configured"]) or (not live_mode(session))
    existing_ips: set[str] = set()
    existing_hosts: set[str] = set()
    remote_error = None
    if not simulate:
        try:
            client = zabbix_client(session)
            for host in client.hosts():
                existing_hosts.add(str(host.get("host") or ""))
                for iface in host.get("interfaces") or []:
                    if iface.get("ip"):
                        existing_ips.add(iface["ip"])
        except (ZabbixError, HTTPException) as exc:
            remote_error = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
            simulate = True
    items = []
    for device in devices:
        hostname = sanitize_hostname(device.hostname or "", device.ip)
        exists = device.zabbix_status == "synced" or device.ip in existing_ips or hostname in existing_hosts
        items.append(
            {
                "id": device.id,
                "ip": device.ip,
                "hostname": device.hostname,
                "device_type": device.device_type,
                "action": "exists" if exists else "create",
                "template": (settings.get("templates") or {}).get(device.device_type),
            }
        )
    return {
        "simulated": simulate,
        "remote_error": remote_error,
        "create": sum(1 for i in items if i["action"] == "create"),
        "exists": sum(1 for i in items if i["action"] == "exists"),
        "items": items,
    }


@app.post("/api/zabbix/sync")
def zabbix_sync(session: Session = Depends(db_session)) -> dict[str, Any]:
    return sync_all(session)


@app.get("/api/collectors")
def list_collectors(session: Session = Depends(db_session)) -> dict[str, Any]:
    rows = collector_query(session).all()
    token = collector_token(session)
    return {
        "items": [serialize_collector(r) for r in rows],
        "token_hint": f"…{token[-4:]}" if token else "",
        "token_set": bool(token),
    }


@app.get("/api/collectors/token")
def get_collector_token(session: Session = Depends(db_session)) -> dict[str, str]:
    # Private ops dashboard: the operator needs the token to configure factory collectors.
    return {"token": collector_token(session)}


@app.post("/api/collectors/{collector_id}/scan")
def trigger_scan(collector_id: str, session: Session = Depends(db_session)) -> dict[str, Any]:
    row = session.get(Collector, collector_id)
    if row is None:
        raise HTTPException(status_code=404, detail="کلکتور پیدا نشد.")
    row.scan_requested = True
    if row.is_demo:
        row.last_scan_at = datetime.now(row.last_seen.tzinfo) if row.last_seen and row.last_seen.tzinfo else datetime.utcnow()
        row.status = "online"
    session.commit()
    return {
        "ok": True,
        "collector_id": collector_id,
        "scan_requested": True,
        "simulated": row.is_demo,
        "message": "اسکن نمونه اجرا شد." if row.is_demo else "درخواست اسکن برای کلکتور ثبت شد.",
    }


@app.put("/api/collectors/{collector_id}")
def update_collector(collector_id: str, body: CollectorConfigIn, session: Session = Depends(db_session)) -> dict[str, Any]:
    row = session.get(Collector, collector_id)
    if row is None:
        raise HTTPException(status_code=404, detail="کلکتور پیدا نشد.")
    if body.name:
        row.name = body.name
    if body.site is not None:
        row.site = body.site
    if body.subnets is not None:
        row.subnets_json = json.dumps(body.subnets, ensure_ascii=False)
    if body.vlans is not None:
        row.vlans_json = json.dumps(body.vlans, ensure_ascii=False)
    if body.snmp_version:
        row.snmp_version = body.snmp_version
    if body.snmp_community:
        row.snmp_community = body.snmp_community
    if body.snmp_v3_user is not None:
        row.snmp_v3_user = body.snmp_v3_user
    if body.snmp_v3_auth:
        row.snmp_v3_auth = body.snmp_v3_auth
    if body.snmp_v3_priv:
        row.snmp_v3_priv = body.snmp_v3_priv
    session.commit()
    return serialize_collector(row)


@app.get("/api/collector/config")
def collector_config(
    collector_id: str = Query(...),
    authorization: str | None = Header(default=None),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require_collector_token(session, authorization)
    row = session.get(Collector, collector_id)
    if row is None:
        return {
            "collector_id": collector_id,
            "scan_requested": True,
            "subnets": [],
            "snmp_version": "2c",
        }
    payload = serialize_collector(row)
    payload["snmp_community"] = row.snmp_community
    payload["snmp_v3_auth"] = row.snmp_v3_auth
    payload["snmp_v3_priv"] = row.snmp_v3_priv
    return payload


@app.post("/api/collector/report")
def collector_report(
    report: dict[str, Any],
    authorization: str | None = Header(default=None),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require_collector_token(session, authorization)
    try:
        return ingest_report(session, report)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


static_dir = Path(STATIC_DIR)
if static_dir.exists():
    app.mount("/assets", StaticFiles(directory=static_dir), name="assets")


@app.get("/")
def index() -> FileResponse:
    index_path = static_dir / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="dashboard missing")
    return FileResponse(index_path)


def safe_static_file(path: str) -> Path | None:
    if not path or path.startswith("api/") or "\x00" in path:
        return None
    base = static_dir.resolve()
    candidate = (static_dir / path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


@app.get("/{path:path}")
def spa_fallback(path: str):
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="not found")
    candidate = safe_static_file(path)
    if candidate is not None:
        return FileResponse(candidate)
    if ".." in Path(path).parts:
        raise HTTPException(status_code=404, detail="not found")
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="not found")
