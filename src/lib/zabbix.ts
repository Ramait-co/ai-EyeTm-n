import { lookup } from "node:dns/promises";
import { isIP } from "node:net";

const BLOCKED = new Set(["metadata.google.internal", "metadata.google.com", "169.254.169.254"]);

export class ZabbixError extends Error {}

export async function validateZabbixUrl(url: string): Promise<string> {
  let parsed: URL;
  try {
    parsed = new URL(url.trim());
  } catch {
    throw new ZabbixError("آدرس زبیکس نامعتبر است.");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new ZabbixError("آدرس زبیکس باید با http یا https شروع شود.");
  }
  if (!parsed.hostname) throw new ZabbixError("نام میزبان زبیکس نامعتبر است.");
  if (parsed.username || parsed.password) throw new ZabbixError("قرار دادن نام کاربری در آدرس مجاز نیست.");
  const host = parsed.hostname.toLowerCase();
  if (BLOCKED.has(host)) throw new ZabbixError("این مقصد برای اتصال زبیکس مجاز نیست.");
  const addresses = isIP(host) ? [host] : (await lookup(host, { all: true })).map((item) => item.address);
  for (const address of addresses) {
    if (address.startsWith("169.254.") || address === "169.254.169.254") {
      throw new ZabbixError("این مقصد برای اتصال زبیکس مجاز نیست.");
    }
  }
  if (parsed.pathname.endsWith("api_jsonrpc.php")) return url.trim();
  const base = `${parsed.protocol}//${parsed.host}${parsed.pathname.replace(/\/$/, "")}`;
  return `${base}/api_jsonrpc.php`;
}

export function sanitizeHostname(value: string, ip: string): string {
  const raw = (value || "").trim() || `host-${ip.replaceAll(".", "-")}`;
  const host = raw.replace(/[^A-Za-z0-9._-]/g, "-").replace(/^-+|-+$/g, "") || `host-${ip.replaceAll(".", "-")}`;
  return host.slice(0, 128);
}

export class ZabbixClient {
  constructor(
    private endpoint: string,
    private token: string,
  ) {}

  static async connect(url: string, token: string) {
    return new ZabbixClient(await validateZabbixUrl(url), token);
  }

  private id = 0;

  async call(method: string, params: unknown = {}, auth = true): Promise<unknown> {
    this.id += 1;
    const headers: Record<string, string> = { "Content-Type": "application/json-rpc" };
    if (auth && this.token) headers.Authorization = `Bearer ${this.token}`;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(this.endpoint, {
        method: "POST",
        headers,
        body: JSON.stringify({ jsonrpc: "2.0", method, params, id: this.id }),
        redirect: "manual",
        signal: controller.signal,
      });
      if (!response.ok) throw new ZabbixError(`زبیکس پاسخ HTTP ${response.status} داد.`);
      const body = (await response.json()) as { error?: { data?: string; message?: string }; result?: unknown };
      if (body.error) throw new ZabbixError(String(body.error.data || body.error.message || "خطای API زبیکس"));
      return body.result;
    } catch (error) {
      if (error instanceof ZabbixError) throw error;
      throw new ZabbixError("ارتباط با زبیکس برقرار نشد.");
    } finally {
      clearTimeout(timer);
    }
  }

  async testConnection() {
    const version = String(await this.call("apiinfo.version", {}, false));
    const hosts = (await this.call("host.get", { output: ["hostid"], limit: 1 })) as unknown[];
    return { ok: true, version, sample_hosts: hosts?.length || 0 };
  }

  async hosts() {
    return ((await this.call("host.get", {
      output: ["hostid", "host", "name", "status"],
      selectInterfaces: ["ip", "dns", "type", "main"],
    })) || []) as Array<{ hostid: string; host: string; name: string; interfaces?: Array<{ ip?: string }> }>;
  }

  async findHost(hostname: string, ip: string) {
    const byName = (await this.call("host.get", {
      output: ["hostid", "host", "name"],
      filter: { host: [hostname] },
      selectInterfaces: ["ip"],
    })) as Array<{ hostid: string; host: string }>;
    if (byName?.length) return byName[0];
    for (const host of await this.hosts()) {
      if ((host.interfaces || []).some((iface) => iface.ip === ip)) return host;
    }
    return null;
  }

  async ensureHostgroup(name: string) {
    const found = (await this.call("hostgroup.get", { output: ["groupid", "name"], filter: { name: [name] } })) as Array<{
      groupid: string;
    }>;
    if (found?.length) return String(found[0].groupid);
    const created = (await this.call("hostgroup.create", { name })) as { groupids: string[] };
    return String(created.groupids[0]);
  }

  async templateIdByName(name: string) {
    if (!name) return null;
    const found = (await this.call("template.get", {
      output: ["templateid", "name"],
      filter: { name: [name] },
    })) as Array<{ templateid: string }>;
    if (found?.length) return String(found[0].templateid);
    const searched = (await this.call("template.get", {
      output: ["templateid", "name"],
      search: { name },
      limit: 1,
    })) as Array<{ templateid: string }>;
    return searched?.length ? String(searched[0].templateid) : null;
  }

  async createHost(opts: {
    hostname: string;
    visibleName: string;
    ip: string;
    groupid: string;
    templateid: string | null;
    deviceType: string;
  }) {
    const useSnmp = ["Switch", "Router", "AP", "Printer", "PLC"].includes(opts.deviceType);
    const iface = useSnmp
      ? {
          type: 2,
          main: 1,
          useip: 1,
          ip: opts.ip,
          dns: "",
          port: "161",
          details: { version: 2, community: "{$SNMP_COMMUNITY}", bulk: 1 },
        }
      : { type: 1, main: 1, useip: 1, ip: opts.ip, dns: "", port: "10050" };
    const params: Record<string, unknown> = {
      host: opts.hostname,
      name: opts.visibleName || opts.hostname,
      groups: [{ groupid: opts.groupid }],
      interfaces: [iface],
    };
    if (opts.templateid) params.templates = [{ templateid: opts.templateid }];
    const created = (await this.call("host.create", params)) as { hostids: string[] };
    return String(created.hostids[0]);
  }
}
