from collector.conflicts import detect_ip_conflicts
from collector.discovery import classify_device, parse_subnets


def test_parse_subnets():
    networks = parse_subnets(["10.20.10.0/24", " 10.20.20.0/24 "])
    assert str(networks[0]) == "10.20.10.0/24"
    assert len(networks) == 2


def test_classify_plc_and_printer():
    assert classify_device([102], "Siemens", "SIMATIC S7-1500") == "PLC"
    assert classify_device([9100, 80], "HP", "LaserJet") == "Printer"
    assert classify_device([8291], "MikroTik", "RouterOS") == "Router"


def test_collector_conflict_detection():
    conflicts = detect_ip_conflicts(
        [
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:25"},
            {"ip": "10.20.40.25", "mac": "B4:B5:2F:40:40:99"},
        ]
    )
    assert len(conflicts) == 1
    assert conflicts[0]["ip"] == "10.20.40.25"
