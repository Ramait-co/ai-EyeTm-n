const OUI: Record<string, string> = {
  "00:1B:54": "Cisco",
  "00:50:56": "VMware",
  "00:0C:29": "VMware",
  "48:8F:5A": "MikroTik",
  "94:57:A5": "HPE",
  "B4:B5:2F": "HP",
  "AC:64:17": "Siemens",
  "00:80:F4": "Schneider Electric",
  "00:00:BC": "Allen-Bradley",
};

export function normalizeMac(mac: string | null | undefined): string {
  if (!mac) return "";
  const hex = mac.toUpperCase().replace(/[^0-9A-F]/g, "");
  if (hex.length !== 12) return mac.toUpperCase();
  return hex.match(/.{2}/g)!.join(":");
}

export function lookupVendor(mac: string | null | undefined, fallback = "Unknown"): string {
  const normalized = normalizeMac(mac);
  return OUI[normalized.slice(0, 8)] || fallback;
}

export type Observation = {
  ip?: string;
  mac?: string;
  vendor?: string;
  hostname?: string | null;
  switch_port?: string | null;
  source?: string;
  seen_at?: string;
};

export function detectIpConflicts(observations: Observation[]) {
  const grouped = new Map<string, Map<string, Record<string, unknown>>>();
  for (const raw of observations) {
    const ip = String(raw.ip || "").trim();
    const mac = normalizeMac(raw.mac);
    if (!ip || !mac) continue;
    if (!grouped.has(ip)) grouped.set(ip, new Map());
    grouped.get(ip)!.set(mac, {
      mac,
      vendor: raw.vendor || lookupVendor(mac),
      hostname: raw.hostname || null,
      switch_port: raw.switch_port || null,
      source: raw.source || "arp",
    });
  }
  const conflicts = [];
  for (const [ip, macs] of grouped) {
    if (macs.size < 2) continue;
    conflicts.push({ ip, mac_count: macs.size, claims: [...macs.values()], status: "active" });
  }
  return conflicts.sort((a, b) => a.ip.localeCompare(b.ip));
}
