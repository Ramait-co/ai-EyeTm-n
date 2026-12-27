"""LAN discovery: ARP cache, optional nmap ping sweep, TCP probes, reverse DNS."""

from __future__ import annotations

import ipaddress
import shutil
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .oui import lookup_vendor, normalize_mac

COMMON_PORTS = [22, 80, 102, 161, 443, 445, 502, 3389, 8080, 8291, 9100, 44818]


def parse_subnets(values: list[str]) -> list[ipaddress.IPv4Network]:
    networks = []
    for value in values:
        value = value.strip()
        if not value:
            continue
        networks.append(ipaddress.ip_network(value, strict=False))
    return networks


def read_arp_cache() -> list[dict[str, str]]:
    observations = []
    try:
        output = subprocess.check_output(["ip", "neigh"], text=True, timeout=8)
    except (subprocess.SubprocessError, FileNotFoundError):
        try:
            output = subprocess.check_output(["arp", "-an"], text=True, timeout=8)
        except (subprocess.SubprocessError, FileNotFoundError):
            return []
        for line in output.splitlines():
            # ? (10.0.0.1) at 00:11:22:33:44:55 [ether] on eth0
            if " at " not in line:
                continue
            try:
                ip = line.split("(")[1].split(")")[0]
                mac = line.split(" at ")[1].split()[0]
            except IndexError:
                continue
            if mac != "<incomplete>":
                observations.append({"ip": ip, "mac": normalize_mac(mac), "source": "arp-cache"})
        return observations

    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5 or "lladdr" not in parts:
            continue
        ip = parts[0]
        mac = parts[parts.index("lladdr") + 1]
        observations.append({"ip": ip, "mac": normalize_mac(mac), "source": "arp-cache"})
    return observations


def nmap_ping_sweep(subnet: str) -> list[str]:
    if not shutil.which("nmap"):
        return []
    try:
        output = subprocess.check_output(
            ["nmap", "-sn", "-n", "--max-retries", "1", "--host-timeout", "3s", subnet],
            text=True,
            timeout=180,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return []
    hosts = []
    for line in output.splitlines():
        if line.startswith("Nmap scan report for "):
            hosts.append(line.rsplit(" ", 1)[-1])
    return hosts


def ping_host(ip: str) -> tuple[bool, float | None, float]:
    try:
        completed = subprocess.run(
            ["ping", "-c", "2", "-W", "1", ip],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return False, None, 100.0
    loss = 100.0
    latency = None
    for line in completed.stdout.splitlines():
        if "packet loss" in line:
            try:
                loss = float(line.split("%")[0].split()[-1])
            except (ValueError, IndexError):
                loss = 100.0 if completed.returncode else 0.0
        if "min/avg/max" in line or "rtt min/avg/max" in line:
            try:
                latency = float(line.split("=")[1].split("/")[1])
            except (ValueError, IndexError):
                latency = None
    alive = completed.returncode == 0 or loss < 100
    return alive, latency, loss


def tcp_probe(ip: str, ports: list[int] | None = None, timeout: float = 0.35) -> list[int]:
    open_ports = []
    for port in ports or COMMON_PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if sock.connect_ex((ip, port)) == 0:
                open_ports.append(port)
        except OSError:
            pass
        finally:
            sock.close()
    return open_ports


def reverse_dns(ip: str) -> str | None:
    try:
        return socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError):
        return None


def classify_device(open_ports: list[int], vendor: str, sysdescr: str | None) -> str:
    text = f"{vendor} {sysdescr or ''}".lower()
    if any(token in text for token in ["s7", "plc", "modicon", "compactlogix", "simatic", "siemens", "schneider"]):
        return "PLC"
    if any(token in text for token in ["printer", "laserjet", "epson", "canon"]):
        return "Printer"
    if any(token in text for token in ["routeros", "mikrotik"]) or 8291 in open_ports:
        return "Router"
    if any(token in text for token in ["aironet", "access point", "cap ac", "wireless"]):
        return "AP"
    if any(token in text for token in ["catalyst", "switch", "ios-xe", "cisco ios"]):
        return "Switch"
    if 9100 in open_ports:
        return "Printer"
    if 102 in open_ports or 502 in open_ports or 44818 in open_ports:
        return "PLC"
    if 3389 in open_ports or 445 in open_ports or 902 in open_ports:
        return "Server"
    if 22 in open_ports and 443 in open_ports:
        return "Switch"
    return "Server" if open_ports else "Unknown"


def discover(subnets: list[str], snmp_lookup=None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    networks = parse_subnets(subnets)
    arp = read_arp_cache()
    arp_by_ip = {item["ip"]: item for item in arp}

    candidates: set[str] = set(arp_by_ip)
    for network in networks:
        swept = nmap_ping_sweep(str(network))
        if swept:
            candidates.update(swept)
        else:
            # Bound the fallback sweep so a /16 cannot explode the scan.
            hosts = list(network.hosts())
            if len(hosts) > 512:
                hosts = hosts[:512]
            candidates.update(str(host) for host in hosts)

    devices: list[dict[str, Any]] = []

    def inspect(ip: str) -> dict[str, Any] | None:
        in_scope = any(ipaddress.ip_address(ip) in network for network in networks) if networks else True
        if not in_scope:
            return None
        alive, latency, loss = ping_host(ip)
        ports = tcp_probe(ip) if alive or ip in arp_by_ip else []
        if not alive and not ports and ip not in arp_by_ip:
            return None
        mac = (arp_by_ip.get(ip) or {}).get("mac") or ""
        vendor = lookup_vendor(mac)
        hostname = reverse_dns(ip)
        sysname = None
        sysdescr = None
        if snmp_lookup:
            snmp = snmp_lookup(ip) or {}
            sysname = snmp.get("sysname")
            sysdescr = snmp.get("sysdescr")
            hostname = hostname or sysname
        health = "offline"
        if alive and loss == 0:
            health = "online"
        elif alive:
            health = "degraded"
        return {
            "ip": ip,
            "mac": mac or f"00:00:00:00:00:00",
            "vendor": vendor,
            "hostname": hostname,
            "device_type": classify_device(ports, vendor, sysdescr),
            "health_status": health if alive or ports else "offline",
            "latency_ms": latency,
            "packet_loss": loss,
            "open_ports": ports,
            "snmp_sysname": sysname,
            "snmp_sysdescr": sysdescr,
        }

    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = [pool.submit(inspect, ip) for ip in sorted(candidates)]
        for future in as_completed(futures):
            item = future.result()
            if item:
                devices.append(item)

    observations = list(arp)
    for device in devices:
        if device.get("mac") and device["mac"] != "00:00:00:00:00:00":
            observations.append(
                {
                    "ip": device["ip"],
                    "mac": device["mac"],
                    "vendor": device.get("vendor"),
                    "hostname": device.get("hostname"),
                    "source": "inventory",
                }
            )
    devices.sort(key=lambda item: tuple(int(p) for p in item["ip"].split(".")))
    return devices, observations
