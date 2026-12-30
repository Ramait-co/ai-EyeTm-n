from __future__ import annotations

import json
import secrets
from typing import Any

from sqlalchemy.orm import Session

from .config import COLLECTOR_TOKEN, DASHBOARD_TOKEN, ZABBIX_API_TOKEN, ZABBIX_DEFAULT_HOSTGROUP, ZABBIX_URL
from .db import Setting

DEFAULT_TEMPLATES = {
    "Switch": "Cisco IOS by SNMP",
    "Router": "MikroTik by SNMP",
    "Server": "Linux by Zabbix agent",
    "AP": "Generic by SNMP",
    "Printer": "Generic by SNMP",
    "PLC": "ICMP Ping",
}


def get_setting(session: Session, key: str, default: str = "") -> str:
    row = session.get(Setting, key)
    if row is None or row.value is None:
        return default
    return row.value


def set_setting(session: Session, key: str, value: str) -> None:
    row = session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value


def ensure_defaults(session: Session) -> None:
    if not get_setting(session, "zabbix_url") and ZABBIX_URL:
        set_setting(session, "zabbix_url", ZABBIX_URL)
    if not get_setting(session, "zabbix_token") and ZABBIX_API_TOKEN:
        set_setting(session, "zabbix_token", ZABBIX_API_TOKEN)
    if not get_setting(session, "zabbix_hostgroup"):
        set_setting(session, "zabbix_hostgroup", ZABBIX_DEFAULT_HOSTGROUP)
    if not get_setting(session, "zabbix_templates"):
        set_setting(session, "zabbix_templates", json.dumps(DEFAULT_TEMPLATES, ensure_ascii=False))
    if not get_setting(session, "collector_token"):
        set_setting(session, "collector_token", COLLECTOR_TOKEN or secrets.token_urlsafe(24))
    if DASHBOARD_TOKEN:
        set_setting(session, "dashboard_token", DASHBOARD_TOKEN)
    elif not get_setting(session, "dashboard_token"):
        generated = secrets.token_urlsafe(24)
        set_setting(session, "dashboard_token", generated)
        print(f"DASHBOARD_TOKEN was empty; generated dashboard token: {generated}", flush=True)
    session.commit()


def zabbix_settings(session: Session, include_secret: bool = False) -> dict[str, Any]:
    token = get_setting(session, "zabbix_token")
    templates_raw = get_setting(session, "zabbix_templates", json.dumps(DEFAULT_TEMPLATES))
    try:
        templates = json.loads(templates_raw)
    except json.JSONDecodeError:
        templates = dict(DEFAULT_TEMPLATES)
    payload = {
        "url": get_setting(session, "zabbix_url"),
        "token_set": bool(token),
        "token_hint": f"…{token[-4:]}" if token else "",
        "default_hostgroup": get_setting(session, "zabbix_hostgroup", ZABBIX_DEFAULT_HOSTGROUP),
        "templates": templates,
        "configured": bool(get_setting(session, "zabbix_url") and token),
    }
    if include_secret:
        payload["token"] = token
    return payload


def collector_token(session: Session) -> str:
    return get_setting(session, "collector_token")


def dashboard_token(session: Session) -> str:
    return get_setting(session, "dashboard_token")
