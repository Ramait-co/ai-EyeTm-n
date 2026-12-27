import json

import httpx

from app.zabbix import ZabbixClient, sanitize_hostname


class FakeZabbix(httpx.BaseTransport):
    def __init__(self):
        self.hosts = [
            {
                "hostid": "10402",
                "host": "sw-core-c9300",
                "name": "sw-core-c9300",
                "interfaces": [{"ip": "10.20.10.2"}],
            }
        ]
        self.created = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        method = payload["method"]
        params = payload.get("params") or {}
        result = None
        if method == "apiinfo.version":
            result = "7.0.10"
        elif method == "host.get":
            filt = (params.get("filter") or {}).get("host")
            if filt:
                result = [h for h in self.hosts if h["host"] in filt]
            else:
                result = list(self.hosts)
        elif method == "hostgroup.get":
            result = [{"groupid": "22", "name": "Discovered hosts"}]
        elif method == "hostgroup.create":
            result = {"groupids": ["23"]}
        elif method == "template.get":
            result = [{"templateid": "10001", "name": "Cisco IOS by SNMP", "host": "Cisco IOS by SNMP"}]
        elif method == "host.create":
            hostid = str(20000 + len(self.created) + 1)
            created = {
                "hostid": hostid,
                "host": params["host"],
                "name": params.get("name"),
                "interfaces": params.get("interfaces") or [],
            }
            self.hosts.append(created)
            self.created.append(params)
            result = {"hostids": [hostid]}
        else:
            return httpx.Response(200, json={"jsonrpc": "2.0", "error": {"message": "unknown", "data": method}, "id": payload["id"]})
        return httpx.Response(200, json={"jsonrpc": "2.0", "result": result, "id": payload["id"]})


def test_sanitize_hostname():
    assert sanitize_hostname("sw core 01", "10.0.0.1") == "sw-core-01"
    assert sanitize_hostname("", "10.0.0.8") == "host-10-0-0-8"


def test_zabbix_client_get_and_create_avoids_duplicates():
    fake = FakeZabbix()
    client = ZabbixClient("http://zabbix.example/api_jsonrpc.php", "token", transport=fake)
    assert client.api_version() == "7.0.10"
    existing = client.find_host("sw-core-c9300", "10.20.10.2")
    assert existing["hostid"] == "10402"
    missing = client.find_host("plc-line-a-s7", "10.20.50.11")
    assert missing is None
    hostid = client.create_host(
        hostname="plc-line-a-s7",
        visible_name="plc-line-a-s7",
        ip="10.20.50.11",
        groupid="22",
        templateid="10001",
        device_type="PLC",
    )
    assert hostid == "20001"
    again = client.find_host("plc-line-a-s7", "10.20.50.11")
    assert again["hostid"] == "20001"
    assert len(fake.created) == 1


def test_demo_sync_marks_pending_hosts(client):
    preview = client.get("/api/zabbix/preview").json()
    assert preview["simulated"] is True
    assert preview["create"] >= 1
    pending_before = client.get("/api/devices", params={"zabbix": "pending"}).json()["total"]
    assert pending_before >= 1
    synced = client.post("/api/devices/sync-all").json()
    assert synced["simulated"] is True
    pending_after = client.get("/api/devices", params={"zabbix": "pending"}).json()["total"]
    assert pending_after == 0
    test = client.post("/api/zabbix/test").json()
    assert test["ok"] is True
    assert test["simulated"] is True


def test_live_sync_uses_mocked_jsonrpc(client, monkeypatch):
    token = client.get("/api/collectors/token").json()["token"]
    report = {
        "collector_id": "factory-line-1",
        "collector_name": "کلکتور خط یک",
        "devices": [
            {
                "ip": "10.20.10.2",
                "mac": "00:1B:54:22:10:02",
                "hostname": "sw-core-c9300",
                "device_type": "Switch",
                "health_status": "online",
            },
            {
                "ip": "10.20.50.11",
                "mac": "AC:64:17:50:50:11",
                "hostname": "plc-line-a-s7",
                "device_type": "PLC",
                "health_status": "online",
            },
        ],
        "arp_observations": [],
    }
    client.post("/api/collector/report", json=report, headers={"Authorization": f"Bearer {token}"})

    fake = FakeZabbix()

    def fake_client(session):
        return ZabbixClient("http://zabbix.example/api_jsonrpc.php", "token", transport=fake)

    import app.main as main

    monkeypatch.setattr(main, "zabbix_client", fake_client)
    monkeypatch.setattr(
        main,
        "zabbix_settings",
        lambda session, include_secret=False: {
            "url": "http://zabbix.example",
            "token": "token",
            "token_set": True,
            "configured": True,
            "default_hostgroup": "Discovered hosts",
            "templates": {"Switch": "Cisco IOS by SNMP", "PLC": "ICMP Ping"},
        },
    )

    devices = client.get("/api/devices").json()["items"]
    plc = next(item for item in devices if item["hostname"] == "plc-line-a-s7")
    result = client.post(f"/api/devices/{plc['id']}/sync").json()
    assert result["action"] == "created"
    assert result["simulated"] is False
    assert fake.created[0]["host"] == "plc-line-a-s7"

    switch = next(item for item in client.get("/api/devices").json()["items"] if item["hostname"] == "sw-core-c9300")
    existing = client.post(f"/api/devices/{switch['id']}/sync").json()
    assert existing["action"] == "exists"
    assert len(fake.created) == 1
