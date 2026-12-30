import { NextRequest } from "next/server";
import {
  collectorConfig,
  collectorToken,
  ensureReady,
  getMode,
  getOverview,
  ingestReport,
  listCollectors,
  listConflicts,
  listDevices,
  previewZabbix,
  resolveConflict,
  saveZabbix,
  syncAll,
  syncOne,
  testZabbix,
  triggerScan,
  updateCollector,
  zabbixSettings,
  ZabbixError,
} from "../../../src/lib/store";
import { validateZabbixUrl } from "../../../src/lib/zabbix";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: { "cache-control": "private, no-store" } });
}

function error(detail: string, status: number) {
  return json({ detail }, status);
}

async function readBody(request: NextRequest) {
  try {
    return await request.json();
  } catch {
    return {};
  }
}

async function dashboardToken() {
  const rows = await (await import("../../../src/lib/db")).sql<{ value: string }>(
    "select value from settings where key = $1",
    ["dashboard_token"],
  );
  return rows[0]?.value || "";
}

function requestDashboardToken(request: NextRequest) {
  const cookie = request.cookies.get("itman_dash")?.value || "";
  const header = request.headers.get("authorization") || "";
  const bearer = header.startsWith("Bearer ") ? header.slice(7).trim() : "";
  return cookie || bearer;
}

async function requireDashboard(request: NextRequest) {
  const expected = await dashboardToken();
  if (!expected || requestDashboardToken(request) !== expected) {
    return error("ورود به داشبورد لازم است.", 401);
  }
  return null;
}

async function requireCollector(request: NextRequest) {
  const header = request.headers.get("authorization") || "";
  const expected = await collectorToken();
  if (!header.startsWith("Bearer ") || header.slice(7).trim() !== expected) {
    return error("توکن کلکتور نامعتبر است.", 401);
  }
  return null;
}

async function handle(request: NextRequest, path: string[]) {
  await ensureReady();
  const method = request.method.toUpperCase();
  const joined = path.join("/");
  const url = new URL(request.url);

  if (joined === "health" && method === "GET") return json({ status: "ok", service: "ai-it-man" });
  if (joined === "session" && method === "GET") {
    const expected = await dashboardToken();
    return json({ authenticated: Boolean(expected) && requestDashboardToken(request) === expected });
  }
  if (joined === "login" && method === "POST") {
    const body = await readBody(request);
    const expected = await dashboardToken();
    if (!expected || String(body.token || "").trim() !== expected) {
      return error("توکن داشبورد نادرست است.", 401);
    }
    const response = json({ ok: true });
    response.cookies.set("itman_dash", expected, {
      httpOnly: true,
      sameSite: "lax",
      secure: url.protocol === "https:",
      maxAge: 12 * 60 * 60,
      path: "/",
    });
    return response;
  }
  if (joined === "logout" && method === "POST") {
    const response = json({ ok: true });
    response.cookies.set("itman_dash", "", { httpOnly: true, path: "/", maxAge: 0 });
    return response;
  }
  if (!joined.startsWith("collector/")) {
    const denied = await requireDashboard(request);
    if (denied) return denied;
  }
  if (joined === "mode" && method === "GET") return json(await getMode());
  if (joined === "overview" && method === "GET") return json(await getOverview());
  if (joined === "devices" && method === "GET") {
    return json(
      await listDevices({
        q: url.searchParams.get("q") || "",
        device_type: url.searchParams.get("device_type") || "",
        status: url.searchParams.get("status") || "",
        vlan: url.searchParams.get("vlan") || "",
        zabbix: url.searchParams.get("zabbix") || "",
      }),
    );
  }
  if (joined === "devices/sync-all" && method === "POST") return json(await syncAll());
  if (path[0] === "devices" && path[2] === "sync" && method === "POST") {
    const result = await syncOne(Number(path[1]));
    return result ? json(result) : error("تجهیز پیدا نشد.", 404);
  }
  if (joined === "conflicts" && method === "GET") return json(await listConflicts(url.searchParams.get("status") || ""));
  if (path[0] === "conflicts" && path[2] === "resolve" && method === "POST") {
    const body = await readBody(request);
    const result = await resolveConflict(Number(path[1]), body.notes);
    return result ? json(result) : error("تعارض پیدا نشد.", 404);
  }
  if (joined === "alerts" && method === "GET") {
    const overview = await getOverview();
    return json({ items: overview.alerts });
  }
  if (joined === "zabbix" && method === "GET") {
    const settings = await zabbixSettings();
    return json({ ...settings, demo: (await getMode()).demo });
  }
  if (joined === "zabbix" && method === "PUT") {
    const body = await readBody(request);
    if (body.url) {
      try {
        await validateZabbixUrl(String(body.url));
      } catch (err) {
        return error(err instanceof Error ? err.message : "آدرس نامعتبر", 400);
      }
    }
    return json(await saveZabbix(body));
  }
  if (joined === "zabbix/test" && method === "POST") {
    try {
      return json(await testZabbix());
    } catch (err) {
      return error(err instanceof Error ? err.message : "اتصال ناموفق", 502);
    }
  }
  if (joined === "zabbix/preview" && method === "GET") return json(await previewZabbix());
  if (joined === "zabbix/sync" && method === "POST") return json(await syncAll());
  if (joined === "collectors" && method === "GET") return json(await listCollectors());
  if (joined === "collectors/token" && method === "GET") return json({ token: await collectorToken() });
  if (path[0] === "collectors" && path[2] === "scan" && method === "POST") {
    const result = await triggerScan(path[1]);
    return result ? json(result) : error("کلکتور پیدا نشد.", 404);
  }
  if (path[0] === "collectors" && path.length === 2 && method === "PUT") {
    const result = await updateCollector(path[1], await readBody(request));
    return result ? json(result) : error("کلکتور پیدا نشد.", 404);
  }
  if (joined === "collector/config" && method === "GET") {
    const denied = await requireCollector(request);
    if (denied) return denied;
    return json(await collectorConfig(url.searchParams.get("collector_id") || ""));
  }
  if (joined === "collector/report" && method === "POST") {
    const denied = await requireCollector(request);
    if (denied) return denied;
    try {
      return json(await ingestReport(await readBody(request)));
    } catch (err) {
      return error(err instanceof Error ? err.message : "گزارش نامعتبر", 400);
    }
  }
  return error("not found", 404);
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  try {
    return await handle(request, path);
  } catch (err) {
    const message = err instanceof ZabbixError || err instanceof Error ? err.message : "خطای سرور";
    return error(message, 500);
  }
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return GET(request, context);
}
export async function PUT(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return GET(request, context);
}
