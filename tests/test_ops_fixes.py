from collector.snmp import _parse_mac, _snmp_args


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_resolved_conflict_stays_resolved_when_claims_unchanged(client):
    token = client.get("/api/collectors/token").json()["token"]
    report = {
        "collector_id": "factory-line-1",
        "devices": [
            {
                "ip": "10.20.10.2",
                "mac": "00:1B:54:22:10:02",
                "hostname": "sw-core-c9300",
                "device_type": "Switch",
                "health_status": "online",
            }
        ],
        "arp_observations": [
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:25"},
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:99"},
        ],
    }
    client.post("/api/collector/report", json=report, headers=_auth(token))
    conflict = client.get("/api/conflicts", params={"status": "active"}).json()["items"][0]
    client.post(f"/api/conflicts/{conflict['id']}/resolve", json={})
    client.post("/api/collector/report", json=report, headers=_auth(token))
    active = client.get("/api/conflicts", params={"status": "active"}).json()
    resolved = client.get("/api/conflicts", params={"status": "resolved"}).json()
    assert active["total"] == 0
    assert resolved["total"] == 1
    assert resolved["items"][0]["ip"] == "10.20.40.25"


def test_placeholder_mac_is_replaced_and_missing_device_goes_offline(client):
    token = client.get("/api/collectors/token").json()["token"]
    first = {
        "collector_id": "factory-line-1",
        "devices": [
            {"ip": "10.20.10.9", "mac": "00:00:00:00:00:00", "hostname": "unknown", "health_status": "online"},
            {"ip": "10.20.10.8", "mac": "00:1B:54:22:10:08", "hostname": "temp-host", "health_status": "online"},
        ],
        "arp_observations": [],
    }
    client.post("/api/collector/report", json=first, headers=_auth(token))
    second = {
        "collector_id": "factory-line-1",
        "devices": [
            {"ip": "10.20.10.9", "mac": "00:1B:54:22:10:09", "hostname": "real-host", "health_status": "online"},
        ],
        "arp_observations": [],
    }
    client.post("/api/collector/report", json=second, headers=_auth(token))
    devices = client.get("/api/devices").json()["items"]
    same_ip = [item for item in devices if item["ip"] == "10.20.10.9"]
    assert len(same_ip) == 1
    assert same_ip[0]["mac"] == "00:1B:54:22:10:09"
    missing = next(item for item in devices if item["ip"] == "10.20.10.8")
    assert missing["health_status"] == "offline"


def test_snmp_v3_args_and_mac_parsing():
    args = _snmp_args("3", "public", "monitor", "auth-secret", "priv-secret")
    assert args[:4] == ["-v", "3", "-u", "monitor"]
    assert "authPriv" in args
    assert _parse_mac("00 1B 54 22 10 02") == "00:1B:54:22:10:02"
