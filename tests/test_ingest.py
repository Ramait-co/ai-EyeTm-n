from app.conflicts import detect_ip_conflicts


def test_demo_overview_loads_sample_factory(client):
    mode = client.get("/api/mode").json()
    assert mode["demo"] is True
    overview = client.get("/api/overview").json()
    assert overview["kpis"]["devices"] >= 20
    assert overview["kpis"]["conflicts"] == 2
    assert overview["kpis"]["online"] >= 1
    devices = client.get("/api/devices").json()
    types = {item["device_type"] for item in devices["items"]}
    assert {"Switch", "Server", "Router", "AP", "Printer", "PLC"} <= types


def test_device_search_and_filter(client):
    cisco = client.get("/api/devices", params={"q": "cisco"}).json()
    assert cisco["total"] >= 1
    assert all("cisco" in (item["vendor"] + item["hostname"] + (item["snmp_sysdescr"] or "")).lower() or item["vendor"] == "Cisco" for item in cisco["items"])
    plcs = client.get("/api/devices", params={"device_type": "PLC"}).json()
    assert plcs["total"] >= 4
    assert all(item["device_type"] == "PLC" for item in plcs["items"])


def test_collector_report_ingests_devices_and_replaces_demo(client):
    token = client.get("/api/collectors/token").json()["token"]
    report = {
        "collector_id": "factory-line-1",
        "collector_name": "کلکتور خط یک",
        "site": "سایت واقعی",
        "hostname": "collector-vm",
        "version": "1.0.0",
        "scanned_at": "2026-12-27T12:00:00+00:00",
        "subnets": ["10.20.10.0/24"],
        "devices": [
            {
                "ip": "10.20.10.2",
                "mac": "00:1B:54:22:10:02",
                "hostname": "sw-core-c9300",
                "device_type": "Switch",
                "vlan": 10,
                "health_status": "online",
                "latency_ms": 1.2,
            },
            {
                "ip": "10.20.10.50",
                "mac": "94:57:A5:20:10:50",
                "hostname": "new-server",
                "device_type": "Server",
                "vlan": 20,
                "health_status": "online",
                "latency_ms": 0.9,
            },
        ],
        "arp_observations": [
            {"ip": "10.20.10.2", "mac": "00:1B:54:22:10:02", "source": "arp"},
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:25", "source": "switch-arp"},
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:99", "source": "gratuitous-arp"},
        ],
    }
    denied = client.post("/api/collector/report", json=report)
    assert denied.status_code == 401

    accepted = client.post(
        "/api/collector/report",
        json=report,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["devices_upserted"] == 2
    assert body["conflicts"] == 1

    mode = client.get("/api/mode").json()
    assert mode["demo"] is False
    devices = client.get("/api/devices").json()
    ips = {item["ip"] for item in devices["items"]}
    assert ips == {"10.20.10.2", "10.20.10.50"}
    conflicts = client.get("/api/conflicts", params={"status": "active"}).json()
    assert conflicts["total"] == 1
    assert conflicts["items"][0]["ip"] == "10.20.40.25"


def test_ingest_conflict_logic_matches_detector():
    observations = [
        {"ip": "10.0.0.8", "mac": "00:11:22:33:44:55"},
        {"ip": "10.0.0.8", "mac": "00:11:22:33:44:66"},
    ]
    assert detect_ip_conflicts(observations)[0]["mac_count"] == 2
