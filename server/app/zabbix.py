"""Zabbix JSON-RPC client for an existing 7.0 / 8.0 LTS server."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

import httpx

BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.google.com",
    "169.254.169.254",
}


class ZabbixError(Exception):
    pass


def validate_zabbix_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ZabbixError("آدرس زبیکس باید با http یا https شروع شود.")
    if not parsed.hostname:
        raise ZabbixError("نام میزبان زبیکس نامعتبر است.")
    if parsed.username or parsed.password:
        raise ZabbixError("قرار دادن نام کاربری در آدرس مجاز نیست.")
    host = parsed.hostname.lower()
    if host in BLOCKED_HOSTS:
        raise ZabbixError("این مقصد برای اتصال زبیکس مجاز نیست.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ZabbixError("نام میزبان زبیکس قابل ترجمه نیست.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_link_local or ip.is_multicast or str(ip) == "169.254.169.254":
            raise ZabbixError("این مقصد برای اتصال زبیکس مجاز نیست.")
    path = parsed.path.rstrip("/")
    if path.endswith("api_jsonrpc.php"):
        return url.strip()
    base = f"{parsed.scheme}://{parsed.netloc}{path}"
    return f"{base}/api_jsonrpc.php"


class ZabbixClient:
    def __init__(self, url: str, token: str, timeout: float = 12.0, transport: httpx.BaseTransport | None = None):
        self.endpoint = validate_zabbix_url(url) if transport is None else url
        self.token = token
        self.timeout = timeout
        self.transport = transport
        self._id = 0

    def call(self, method: str, params: Any | None = None, auth: bool = True) -> Any:
        self._id += 1
        payload = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params if params is not None else {},
            "id": self._id,
        }
        headers = {"Content-Type": "application/json-rpc"}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=False) as client:
                response = client.post(self.endpoint, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise ZabbixError(f"ارتباط با زبیکس برقرار نشد: {exc.__class__.__name__}") from exc
        if response.status_code >= 400:
            raise ZabbixError(f"زبیکس پاسخ HTTP {response.status_code} داد.")
        try:
            body = response.json()
        except ValueError as exc:
            raise ZabbixError("پاسخ زبیکس JSON معتبر نیست.") from exc
        if "error" in body:
            err = body["error"]
            message = err.get("data") or err.get("message") or "خطای API زبیکس"
            raise ZabbixError(str(message))
        return body.get("result")

    def api_version(self) -> str:
        return str(self.call("apiinfo.version", {}, auth=False))

    def test_connection(self) -> dict[str, Any]:
        version = self.api_version()
        hosts = self.call("host.get", {"output": ["hostid"], "limit": 1})
        return {"ok": True, "version": version, "sample_hosts": len(hosts or [])}

    def hostgroups(self) -> list[dict[str, Any]]:
        return self.call("hostgroup.get", {"output": ["groupid", "name"], "sortfield": "name"}) or []

    def templates(self) -> list[dict[str, Any]]:
        return self.call("template.get", {"output": ["templateid", "host", "name"], "sortfield": "name"}) or []

    def hosts(self) -> list[dict[str, Any]]:
        return (
            self.call(
                "host.get",
                {
                    "output": ["hostid", "host", "name", "status"],
                    "selectInterfaces": ["ip", "dns", "type", "main"],
                    "selectHostGroups": ["groupid", "name"],
                },
            )
            or []
        )

    def find_host(self, hostname: str, ip: str) -> dict[str, Any] | None:
        by_name = self.call(
            "host.get",
            {
                "output": ["hostid", "host", "name"],
                "filter": {"host": [hostname]},
                "selectInterfaces": ["ip"],
            },
        ) or []
        if by_name:
            return by_name[0]
        all_hosts = self.hosts()
        for host in all_hosts:
            for iface in host.get("interfaces") or []:
                if iface.get("ip") == ip:
                    return host
        return None

    def ensure_hostgroup(self, name: str) -> str:
        found = self.call("hostgroup.get", {"output": ["groupid", "name"], "filter": {"name": [name]}}) or []
        if found:
            return str(found[0]["groupid"])
        created = self.call("hostgroup.create", {"name": name})
        return str(created["groupids"][0])

    def template_id_by_name(self, name: str) -> str | None:
        if not name:
            return None
        found = self.call(
            "template.get",
            {"output": ["templateid", "name", "host"], "filter": {"name": [name]}},
        ) or []
        if found:
            return str(found[0]["templateid"])
        found = self.call(
            "template.get",
            {"output": ["templateid", "name", "host"], "search": {"name": name}, "limit": 1},
        ) or []
        return str(found[0]["templateid"]) if found else None

    def create_host(
        self,
        hostname: str,
        visible_name: str,
        ip: str,
        groupid: str,
        templateid: str | None,
        device_type: str,
        snmp_community: str = "public",
        snmp_version: str = "2c",
        snmp_v3_user: str | None = None,
        snmp_v3_auth: str | None = None,
        snmp_v3_priv: str | None = None,
    ) -> str:
        use_snmp = device_type in {"Switch", "Router", "AP", "Printer", "PLC"}
        if use_snmp:
            details: dict[str, Any]
            if str(snmp_version) in {"3", "v3"} and snmp_v3_user:
                details = {
                    "version": 3,
                    "bulk": 1,
                    "securityname": snmp_v3_user,
                    "securitylevel": 2 if snmp_v3_priv else (1 if snmp_v3_auth else 0),
                    "authprotocol": 1,
                    "authpassphrase": snmp_v3_auth or "",
                    "privprotocol": 1,
                    "privpassphrase": snmp_v3_priv or "",
                }
            else:
                details = {
                    "version": 1 if str(snmp_version) in {"1", "v1"} else 2,
                    "community": snmp_community or "public",
                    "bulk": 1,
                }
            interface = {
                "type": 2,
                "main": 1,
                "useip": 1,
                "ip": ip,
                "dns": "",
                "port": "161",
                "details": details,
            }
        else:
            interface = {
                "type": 1,
                "main": 1,
                "useip": 1,
                "ip": ip,
                "dns": "",
                "port": "10050",
            }
        params: dict[str, Any] = {
            "host": hostname,
            "name": visible_name or hostname,
            "groups": [{"groupid": groupid}],
            "interfaces": [interface],
        }
        if templateid:
            params["templates"] = [{"templateid": templateid}]
        created = self.call("host.create", params)
        return str(created["hostids"][0])


def sanitize_hostname(value: str, ip: str) -> str:
    raw = (value or "").strip() or f"host-{ip.replace('.', '-')}"
    cleaned = []
    for ch in raw:
        if ch.isalnum() or ch in "._-":
            cleaned.append(ch)
        else:
            cleaned.append("-")
    host = "".join(cleaned).strip("-") or f"host-{ip.replace('.', '-')}"
    return host[:128]
