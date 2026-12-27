from app.conflicts import detect_ip_conflicts
from app.oui import lookup_vendor, normalize_mac


def test_normalize_mac_accepts_common_formats():
    assert normalize_mac("00-1b-54-22-10-02") == "00:1B:54:22:10:02"
    assert normalize_mac("001b.5422.1002") == "00:1B:54:22:10:02"


def test_lookup_vendor_from_oui():
    assert lookup_vendor("00:1B:54:22:10:02") == "Cisco"
    assert lookup_vendor("48:8F:5A:11:20:01") == "MikroTik"
    assert lookup_vendor("AC:64:17:50:50:11") == "Siemens"


def test_detects_conflict_when_two_macs_claim_same_ip():
    observations = [
        {"ip": "10.20.50.18", "mac": "AC:64:17:50:50:18", "hostname": "hmi-a", "source": "switch-arp"},
        {"ip": "10.20.50.18", "mac": "00:0C:29:9A:18:77", "hostname": "laptop", "source": "gratuitous-arp"},
        {"ip": "10.20.50.11", "mac": "AC:64:17:50:50:11", "hostname": "plc-a", "source": "switch-arp"},
    ]
    conflicts = detect_ip_conflicts(observations)
    assert len(conflicts) == 1
    assert conflicts[0]["ip"] == "10.20.50.18"
    macs = {claim["mac"] for claim in conflicts[0]["claims"]}
    assert macs == {"AC:64:17:50:50:18", "00:0C:29:9A:18:77"}


def test_same_mac_repeated_is_not_a_conflict():
    observations = [
        {"ip": "10.20.10.2", "mac": "00:1B:54:22:10:02", "source": "arp"},
        {"ip": "10.20.10.2", "mac": "00-1B-54-22-10-02", "source": "switch-mac"},
    ]
    assert detect_ip_conflicts(observations) == []
