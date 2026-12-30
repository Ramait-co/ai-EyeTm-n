import { randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { sql } from "./db";
import { detectIpConflicts, lookupVendor, normalizeMac, type Observation } from "./conflicts";
import { sanitizeHostname, ZabbixClient, ZabbixError } from "./zabbix";

export const DEFAULT_TEMPLATES: Record<string, string> = {
  Switch: "Cisco IOS by SNMP",
  Router: "MikroTik by SNMP",
  Server: "Linux by Zabbix agent",
  AP: "Generic by SNMP",
  Printer: "Generic by SNMP",
  PLC: "ICMP Ping",
};

type DeviceRow = Record<string, unknown>;

function minutesAgo(min: number) {
  return new Date(Date.now() - min * 60_000).toISOString();
}

async function getSetting(key: string, fallback = "") {
  const rows = await sql<{ value: string }>("select value from settings where key = $1", [key]);
  return rows[0]?.value ?? fallback;
}

async function setSetting(key: string, value: string) {
  await sql(
    "insert into settings(key, value) values ($1, $2) on conflict (key) do update set value = excluded.value",
    [key, value],
  );
}

export async function ensureReady() {
  if (!(await getSetting("zabbix_url")) && process.env.ZABBIX_URL) {
    await setSetting("zabbix_url", process.env.ZABBIX_URL.trim());
  }
  if (!(await getSetting("zabbix_token")) && process.env.ZABBIX_API_TOKEN) {
    await setSetting("zabbix_token", process.env.ZABBIX_API_TOKEN.trim());
  }
  if (!(await getSetting("zabbix_hostgroup"))) {
    await setSetting("zabbix_hostgroup", process.env.ZABBIX_DEFAULT_HOSTGROUP || "Discovered hosts");
  }
  if (!(await getSetting("zabbix_templates"))) {
    await setSetting("zabbix_templates", JSON.stringify(DEFAULT_TEMPLATES));
  }
  if (!(await getSetting("collector_token"))) {
    await setSetting("collector_token", process.env.COLLECTOR_TOKEN || randomBytes(18).toString("base64url"));
  }
  if (process.env.DASHBOARD_TOKEN?.trim()) {
    await setSetting("dashboard_token", process.env.DASHBOARD_TOKEN.trim());
  } else if (!(await getSetting("dashboard_token"))) {
    await setSetting("dashboard_token", randomBytes(18).toString("base64url"));
  }
  const live = await sql<{ n: string }>("select count(*)::text as n from collectors where is_demo = false");
  if (Number(live[0]?.n || 0) === 0) {
    const demo = await sql<{ n: string }>("select count(*)::text as n from devices where is_demo = true");
    if (Number(demo[0]?.n || 0) === 0) await seedDemo();
  }
}

async function seedDemo() {
  const payload = JSON.parse(await readFile(path.join(process.cwd(), "data", "demo-factory.json"), "utf8"));
  await sql("delete from alerts where is_demo = true");
  await sql("delete from ip_conflicts where is_demo = true");
  await sql("delete from devices where is_demo = true");
  await sql("delete from collectors where is_demo = true");
  const collector = payload.collectors[0];
  await sql(
    `insert into collectors (id, name, site, status, hostname, version, subnets_json, vlans_json, snmp_version, snmp_community, is_demo, last_seen, last_scan_at)
     values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,true,$11,$12)`,
    [
      collector.id,
      collector.name,
      collector.site,
      collector.status,
      collector.hostname,
      collector.version,
      JSON.stringify(collector.subnets || []),
      JSON.stringify(collector.vlans || []),
      collector.snmp_version || "2c",
      collector.snmp_community_set ? "********" : null,
      minutesAgo(collector.last_seen_offset_min || 1),
      minutesAgo(collector.last_scan_offset_min || 4),
    ],
  );
  for (const item of payload.devices) {
    const mac = normalizeMac(item.mac);
    await sql(
      `insert into devices (ip, mac, vendor, hostname, device_type, vlan, health_status, latency_ms, packet_loss, zabbix_status, zabbix_hostid, snmp_sysname, snmp_sysdescr, switch_port, open_ports, collector_id, is_demo, first_seen, last_seen)
       values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,true,$17,$18)`,
      [
        item.ip,
        mac,
        item.vendor || lookupVendor(mac),
        item.hostname,
        item.device_type,
        item.vlan,
        item.health_status,
        item.latency_ms,
        item.packet_loss,
        item.zabbix_status,
        item.zabbix_hostid,
        item.snmp_sysname,
        item.snmp_sysdescr,
        item.switch_port,
        JSON.stringify(item.open_ports || []),
        collector.id,
        minutesAgo(12 * 24 * 60),
        minutesAgo(item.last_seen_offset_min || 1),
      ],
    );
  }
  for (const item of payload.conflicts) {
    await sql(
      `insert into ip_conflicts (ip, status, notes, claims_json, is_demo, first_seen, last_seen)
       values ($1,$2,$3,$4,true,$5,$6)`,
      [
        item.ip,
        item.status,
        item.notes,
        JSON.stringify(item.claims || []),
        minutesAgo(item.first_seen_offset_min || 30),
        minutesAgo(item.last_seen_offset_min || 1),
      ],
    );
  }
  for (const item of payload.alerts) {
    await sql(
      `insert into alerts (severity, title, message, device_ip, is_demo, created_at) values ($1,$2,$3,$4,true,$5)`,
      [item.severity, item.title, item.message, item.device_ip, minutesAgo(item.offset_min || 1)],
    );
  }
}

export async function liveMode() {
  const live = await sql<{ n: string }>("select count(*)::text as n from collectors where is_demo = false");
  return Number(live[0]?.n || 0) > 0;
}

function demoFlag(live: boolean) {
  return live ? false : true;
}

export async function zabbixSettings(includeSecret = false) {
  const token = await getSetting("zabbix_token");
  let templates = DEFAULT_TEMPLATES;
  try {
    templates = { ...DEFAULT_TEMPLATES, ...JSON.parse(await getSetting("zabbix_templates", "{}")) };
  } catch {
    templates = DEFAULT_TEMPLATES;
  }
  const url = await getSetting("zabbix_url");
  const payload: Record<string, unknown> = {
    url,
    token_set: Boolean(token),
    token_hint: token ? `…${token.slice(-4)}` : "",
    default_hostgroup: await getSetting("zabbix_hostgroup", "Discovered hosts"),
    templates,
    configured: Boolean(url && token),
  };
  if (includeSecret) payload.token = token;
  return payload;
}

export async function collectorToken() {
  return getSetting("collector_token");
}

function serializeDevice(row: DeviceRow) {
  let ports: unknown[] = [];
  try {
    ports = JSON.parse(String(row.open_ports || "[]"));
  } catch {
    ports = [];
  }
  return { ...row, open_ports: ports, is_demo: Boolean(row.is_demo) };
}

function serializeConflict(row: DeviceRow) {
  let claims: unknown[] = [];
  try {
    claims = JSON.parse(String(row.claims_json || "[]"));
  } catch {
    claims = [];
  }
  return {
    id: row.id,
    ip: row.ip,
    status: row.status,
    notes: row.notes,
    claims,
    mac_count: claims.length,
    is_demo: Boolean(row.is_demo),
    first_seen: row.first_seen,
    last_seen: row.last_seen,
    resolved_at: row.resolved_at,
  };
}

function serializeCollector(row: DeviceRow) {
  return {
    id: row.id,
    name: row.name,
    site: row.site,
    status: row.status,
    hostname: row.hostname,
    version: row.version,
    subnets: JSON.parse(String(row.subnets_json || "[]")),
    vlans: JSON.parse(String(row.vlans_json || "[]")),
    snmp_version: row.snmp_version,
    snmp_community_set: Boolean(row.snmp_community),
    snmp_v3_user: row.snmp_v3_user,
    scan_requested: Boolean(row.scan_requested),
    is_demo: Boolean(row.is_demo),
    last_seen: row.last_seen,
    last_scan_at: row.last_scan_at,
  };
}

export async function getMode() {
  const demo = !(await liveMode());
  const settings = await zabbixSettings();
  return {
    demo,
    site: demo ? "کارخانه نمونه آیریک" : null,
    label: demo ? "حالت نمونه — کارخانه نمونه آیریک" : "حالت عملیاتی",
    zabbix_configured: settings.configured,
  };
}

export async function getOverview() {
  const live = await liveMode();
  const demo = demoFlag(live);
  const devices = await sql<DeviceRow>("select * from devices where is_demo = $1", [demo]);
  const conflicts = await sql<DeviceRow>("select * from ip_conflicts where is_demo = $1 and status = 'active'", [demo]);
  const alerts = await sql<DeviceRow>("select * from alerts where is_demo = $1 order by created_at desc limit 8", [demo]);
  const collectors = await sql<DeviceRow>("select * from collectors where is_demo = $1", [demo]);
  const total = devices.length;
  const synced = devices.filter((d) => d.zabbix_status === "synced").length;
  const by_type: Record<string, number> = {};
  for (const device of devices) {
    const type = String(device.device_type);
    by_type[type] = (by_type[type] || 0) + 1;
  }
  return {
    demo: !live,
    kpis: {
      devices: total,
      online: devices.filter((d) => d.health_status === "online").length,
      offline: devices.filter((d) => d.health_status === "offline").length,
      degraded: devices.filter((d) => d.health_status === "degraded").length,
      conflicts: conflicts.length,
      zabbix_synced: synced,
      zabbix_pending: devices.filter((d) => d.zabbix_status === "pending").length,
      zabbix_coverage: total ? Math.round((synced / total) * 1000) / 10 : 0,
      collectors: collectors.length,
      collectors_online: collectors.filter((c) => c.status === "online").length,
    },
    by_type,
    alerts,
    conflicts: conflicts.map(serializeConflict),
  };
}

export async function listDevices(filters: Record<string, string>) {
  const demo = demoFlag(await liveMode());
  let rows = await sql<DeviceRow>("select * from devices where is_demo = $1", [demo]);
  const needle = (filters.q || "").trim().toLowerCase();
  rows = rows.filter((device) => {
    if (needle) {
      const blob = [device.ip, device.mac, device.hostname, device.vendor, device.device_type, device.snmp_sysname]
        .map((v) => String(v || "").toLowerCase())
        .join(" ");
      if (!blob.includes(needle)) return false;
    }
    if (filters.device_type && device.device_type !== filters.device_type) return false;
    if (filters.status && device.health_status !== filters.status) return false;
    if (filters.vlan && String(device.vlan || "") !== filters.vlan) return false;
    if (filters.zabbix && device.zabbix_status !== filters.zabbix) return false;
    return true;
  });
  rows.sort((a, b) => String(a.ip).localeCompare(String(b.ip), undefined, { numeric: true }));
  return { items: rows.map(serializeDevice), total: rows.length };
}

export async function listConflicts(status = "") {
  const demo = demoFlag(await liveMode());
  const rows = status
    ? await sql<DeviceRow>("select * from ip_conflicts where is_demo = $1 and status = $2 order by last_seen desc", [demo, status])
    : await sql<DeviceRow>("select * from ip_conflicts where is_demo = $1 order by last_seen desc", [demo]);
  return { items: rows.map(serializeConflict), total: rows.length };
}

export async function resolveConflict(id: number, notes?: string) {
  const rows = await sql<DeviceRow>("select * from ip_conflicts where id = $1", [id]);
  if (!rows[0]) return null;
  await sql("update ip_conflicts set status = 'resolved', resolved_at = now(), notes = coalesce($2, notes) where id = $1", [
    id,
    notes || null,
  ]);
  const updated = await sql<DeviceRow>("select * from ip_conflicts where id = $1", [id]);
  return serializeConflict(updated[0]);
}

export async function listCollectors() {
  const demo = demoFlag(await liveMode());
  const rows = await sql<DeviceRow>("select * from collectors where is_demo = $1", [demo]);
  const token = await collectorToken();
  return { items: rows.map(serializeCollector), token_hint: token ? `…${token.slice(-4)}` : "", token_set: Boolean(token) };
}

export async function triggerScan(id: string) {
  const rows = await sql<DeviceRow>("select * from collectors where id = $1", [id]);
  if (!rows[0]) return null;
  await sql("update collectors set scan_requested = true, last_scan_at = case when is_demo then now() else last_scan_at end, status = case when is_demo then 'online' else status end where id = $1", [id]);
  return {
    ok: true,
    collector_id: id,
    scan_requested: true,
    simulated: Boolean(rows[0].is_demo),
    message: rows[0].is_demo ? "اسکن نمونه اجرا شد." : "درخواست اسکن برای کلکتور ثبت شد.",
  };
}

export async function updateCollector(id: string, body: Record<string, unknown>) {
  const rows = await sql<DeviceRow>("select * from collectors where id = $1", [id]);
  if (!rows[0]) return null;
  const current = rows[0];
  await sql(
    `update collectors set name = $2, site = $3, subnets_json = $4, vlans_json = $5, snmp_version = $6,
     snmp_community = coalesce($7, snmp_community), snmp_v3_user = coalesce($8, snmp_v3_user) where id = $1`,
    [
      id,
      body.name || current.name,
      body.site ?? current.site,
      JSON.stringify(body.subnets ?? JSON.parse(String(current.subnets_json || "[]"))),
      JSON.stringify(body.vlans ?? JSON.parse(String(current.vlans_json || "[]"))),
      body.snmp_version || current.snmp_version,
      body.snmp_community || null,
      body.snmp_v3_user ?? null,
    ],
  );
  const updated = await sql<DeviceRow>("select * from collectors where id = $1", [id]);
  return serializeCollector(updated[0]);
}

export async function saveZabbix(body: { url?: string; token?: string | null; default_hostgroup?: string; templates?: Record<string, string> }) {
  await setSetting("zabbix_url", (body.url || "").trim());
  if (body.token) await setSetting("zabbix_token", body.token.trim());
  await setSetting("zabbix_hostgroup", (body.default_hostgroup || "Discovered hosts").trim());
  await setSetting("zabbix_templates", JSON.stringify({ ...DEFAULT_TEMPLATES, ...(body.templates || {}) }));
  return zabbixSettings();
}

async function clientOrNull() {
  const settings = await zabbixSettings(true);
  if (!settings.configured) return null;
  return ZabbixClient.connect(String(settings.url), String(settings.token));
}

export async function testZabbix() {
  const settings = await zabbixSettings(true);
  if (!settings.configured) {
    return {
      ok: true,
      simulated: true,
      version: "demo",
      message: "زبیکس هنوز پیکربندی نشده است. در حالت نمونه، اتصال شبیه‌سازی می‌شود.",
    };
  }
  const client = await ZabbixClient.connect(String(settings.url), String(settings.token));
  const result = await client.testConnection();
  return { ...result, simulated: false, message: `اتصال برقرار شد. نسخه API: ${result.version}` };
}

async function syncDevice(device: DeviceRow, client: ZabbixClient | null, simulate: boolean) {
  const hostname = sanitizeHostname(String(device.hostname || device.snmp_sysname || ""), String(device.ip));
  if (simulate || !client) {
    if (device.zabbix_status === "synced" && device.zabbix_hostid) {
      return { id: device.id, ip: device.ip, action: "exists", hostid: device.zabbix_hostid, simulated: true };
    }
    const hostid = device.zabbix_hostid || `sim-${device.id}`;
    await sql("update devices set zabbix_status = 'synced', zabbix_hostid = $2 where id = $1", [device.id, hostid]);
    return { id: device.id, ip: device.ip, action: "created", hostid, simulated: true };
  }
  const existing = await client.findHost(hostname, String(device.ip));
  if (existing) {
    await sql("update devices set zabbix_status = 'synced', zabbix_hostid = $2 where id = $1", [device.id, existing.hostid]);
    return { id: device.id, ip: device.ip, action: "exists", hostid: existing.hostid, simulated: false };
  }
  const settings = await zabbixSettings();
  const groupid = await client.ensureHostgroup(String(settings.default_hostgroup));
  const templates = settings.templates as Record<string, string>;
  const templateName = templates[String(device.device_type)] || DEFAULT_TEMPLATES[String(device.device_type)];
  const templateid = templateName ? await client.templateIdByName(templateName) : null;
  const hostid = await client.createHost({
    hostname,
    visibleName: String(device.hostname || hostname),
    ip: String(device.ip),
    groupid,
    templateid,
    deviceType: String(device.device_type),
  });
  await sql("update devices set zabbix_status = 'synced', zabbix_hostid = $2 where id = $1", [device.id, hostid]);
  return { id: device.id, ip: device.ip, action: "created", hostid, simulated: false };
}

export async function syncOne(id: number) {
  const rows = await sql<DeviceRow>("select * from devices where id = $1", [id]);
  if (!rows[0]) return null;
  const settings = await zabbixSettings(true);
  const simulate = !settings.configured || Boolean(rows[0].is_demo);
  const client = simulate ? null : await clientOrNull();
  try {
    return await syncDevice(rows[0], client, simulate);
  } catch (error) {
    await sql("update devices set zabbix_status = 'error' where id = $1", [id]);
    throw error;
  }
}

export async function syncAll() {
  const demo = demoFlag(await liveMode());
  const devices = await sql<DeviceRow>("select * from devices where is_demo = $1 and zabbix_status <> 'skipped'", [demo]);
  const settings = await zabbixSettings(true);
  const simulate = !settings.configured || !(await liveMode());
  const client = simulate ? null : await clientOrNull();
  const results = [];
  const errors = [];
  for (const device of devices) {
    try {
      results.push(await syncDevice(device, client, simulate));
    } catch (error) {
      await sql("update devices set zabbix_status = 'error' where id = $1", [device.id]);
      errors.push({ id: device.id, ip: device.ip, error: error instanceof Error ? error.message : "error" });
    }
  }
  return {
    ok: errors.length === 0,
    simulated: simulate,
    created: results.filter((r) => r.action === "created").length,
    exists: results.filter((r) => r.action === "exists").length,
    errors,
    results,
  };
}

export async function previewZabbix() {
  const demo = demoFlag(await liveMode());
  const devices = await sql<DeviceRow>("select * from devices where is_demo = $1 and zabbix_status <> 'skipped'", [demo]);
  const settings = await zabbixSettings(true);
  let simulate = !settings.configured || !(await liveMode());
  const existingIps = new Set<string>();
  const existingHosts = new Set<string>();
  let remote_error = null;
  if (!simulate) {
    try {
      const client = await clientOrNull();
      for (const host of (await client?.hosts()) || []) {
        existingHosts.add(host.host);
        for (const iface of host.interfaces || []) if (iface.ip) existingIps.add(iface.ip);
      }
    } catch (error) {
      remote_error = error instanceof Error ? error.message : "error";
      simulate = true;
    }
  }
  const templates = settings.templates as Record<string, string>;
  const items = devices.map((device) => {
    const hostname = sanitizeHostname(String(device.hostname || ""), String(device.ip));
    const exists =
      device.zabbix_status === "synced" || existingIps.has(String(device.ip)) || existingHosts.has(hostname);
    return {
      id: device.id,
      ip: device.ip,
      hostname: device.hostname,
      device_type: device.device_type,
      action: exists ? "exists" : "create",
      template: templates[String(device.device_type)],
    };
  });
  return {
    simulated: simulate,
    remote_error,
    create: items.filter((i) => i.action === "create").length,
    exists: items.filter((i) => i.action === "exists").length,
    items,
  };
}

export async function ingestReport(report: Record<string, unknown>) {
  const collectorId = String(report.collector_id || "").trim();
  if (!collectorId) throw new Error("collector_id is required");
  await sql("delete from alerts where is_demo = true");
  await sql("delete from ip_conflicts where is_demo = true");
  await sql("delete from devices where is_demo = true");
  await sql("delete from collectors where is_demo = true");
  await sql(
    `insert into collectors (id, name, site, status, hostname, version, subnets_json, vlans_json, is_demo, last_seen, last_scan_at, scan_requested)
     values ($1,$2,$3,'online',$4,$5,$6,$7,false,now(),now(),false)
     on conflict (id) do update set name = excluded.name, site = excluded.site, status = 'online', hostname = excluded.hostname,
       version = excluded.version, subnets_json = excluded.subnets_json, vlans_json = excluded.vlans_json, is_demo = false,
       last_seen = now(), last_scan_at = now(), scan_requested = false`,
    [
      collectorId,
      report.collector_name || collectorId,
      report.site || "",
      report.hostname || null,
      report.version || null,
      JSON.stringify(report.subnets || []),
      JSON.stringify(report.vlans || []),
    ],
  );
  const devices = (report.devices as Array<Record<string, unknown>>) || [];
  let upserted = 0;
  for (const item of devices) {
    const ip = String(item.ip || "").trim();
    const mac = normalizeMac(String(item.mac || ""));
    if (!ip || !mac) continue;
    await sql(
      `insert into devices (ip, mac, vendor, hostname, device_type, vlan, health_status, latency_ms, packet_loss, snmp_sysname, snmp_sysdescr, switch_port, open_ports, collector_id, is_demo, last_seen)
       values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,false,now())
       on conflict (ip, mac) do update set vendor = excluded.vendor, hostname = excluded.hostname, device_type = excluded.device_type,
         vlan = excluded.vlan, health_status = excluded.health_status, latency_ms = excluded.latency_ms, packet_loss = excluded.packet_loss,
         snmp_sysname = excluded.snmp_sysname, snmp_sysdescr = excluded.snmp_sysdescr, switch_port = excluded.switch_port,
         open_ports = excluded.open_ports, collector_id = excluded.collector_id, is_demo = false, last_seen = now()`,
      [
        ip,
        mac,
        item.vendor || lookupVendor(mac),
        item.hostname || null,
        item.device_type || "Unknown",
        item.vlan ?? null,
        item.health_status || "unknown",
        item.latency_ms ?? null,
        item.packet_loss ?? null,
        item.snmp_sysname || null,
        item.snmp_sysdescr || null,
        item.switch_port || null,
        JSON.stringify(item.open_ports || []),
        collectorId,
      ],
    );
    upserted += 1;
  }
  const observations: Observation[] = [
    ...(((report.arp_observations as Observation[]) || [])),
    ...devices.map((d) => ({
      ip: String(d.ip || ""),
      mac: String(d.mac || ""),
      vendor: String(d.vendor || ""),
      hostname: (d.hostname as string) || null,
      switch_port: (d.switch_port as string) || null,
      source: "inventory",
    })),
  ];
  const detected = detectIpConflicts(observations);
  await sql("update ip_conflicts set status = 'resolved', resolved_at = now() where is_demo = false and status = 'active'");
  for (const item of detected) {
    await sql(
      `insert into ip_conflicts (ip, status, claims_json, is_demo, first_seen, last_seen) values ($1,'active',$2,false,now(),now())`,
      [item.ip, JSON.stringify(item.claims)],
    );
    await sql(
      `insert into alerts (severity, title, message, device_ip, is_demo) values ('critical',$1,$2,$3,false)`,
      [`تعارض IP فعال روی ${item.ip}`, "بیش از یک MAC برای این آدرس دیده شد.", item.ip],
    );
  }
  return { ok: true, collector_id: collectorId, devices_upserted: upserted, conflicts: detected.length };
}

export async function collectorConfig(collectorId: string) {
  const rows = await sql<DeviceRow>("select * from collectors where id = $1", [collectorId]);
  if (!rows[0]) {
    return { collector_id: collectorId, scan_requested: true, subnets: [], snmp_version: "2c" };
  }
  return {
    ...serializeCollector(rows[0]),
    snmp_community: rows[0].snmp_community,
    snmp_v3_auth: rows[0].snmp_v3_auth,
    snmp_v3_priv: rows[0].snmp_v3_priv,
  };
}

export { ZabbixError };
