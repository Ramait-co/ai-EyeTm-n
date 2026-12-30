const state = {
  view: "overview",
  mode: null,
  overview: null,
  devices: [],
  conflicts: [],
  collectors: [],
  zabbix: null,
  filters: { q: "", device_type: "", status: "", vlan: "", zabbix: "" },
};

const titles = {
  overview: ["نمای کلی", "شاخص‌های سلامت، پوشش زبیکس و هشدارهای اخیر"],
  inventory: ["موجودی تجهیزات", "جستجو، فیلتر و افزودن میزبان به زبیکس"],
  conflicts: ["مرکز تعارض IP", "چند MAC روی یک آدرس؛ از ARP و جدول سوئیچ"],
  zabbix: ["زبیکس و همگام‌سازی", "اتصال به سرور زبیکس موجود، پیش‌نمایش و همگام‌سازی"],
  collectors: ["کلکتورهای سایت", "اسکن درخواستی، ساب‌نت و اعتبار SNMP"],
  settings: ["تنظیمات", "آدرس زبیکس، توکن API و نگاشت قالب‌ها"],
};

const $ = (sel) => document.querySelector(sel);
const viewEl = $("#view");

function toast(message) {
  const body = $("#toast-body");
  const el = $("#toast");
  if (body) body.textContent = message;
  if (window.bootstrap?.Toast && el) {
    bootstrap.Toast.getOrCreateInstance(el, { delay: 2800 }).show();
    return;
  }
  el?.classList.add("show");
  setTimeout(() => el?.classList.remove("show"), 2800);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function faStatus(value) {
  return (
    {
      online: "آنلاین",
      offline: "آفلاین",
      degraded: "ناپایدار",
      synced: "همگام",
      pending: "در انتظار",
      skipped: "رد شده",
      error: "خطا",
      active: "فعال",
      resolved: "رفع‌شده",
      unknown: "نامشخص",
      critical: "بحرانی",
      warning: "هشدار",
      info: "اطلاع",
    }[value] || value || "—"
  );
}

function faType(value) {
  return (
    {
      Switch: "سوئیچ",
      Server: "سرور",
      Router: "روتر",
      AP: "اکسس‌پوینت",
      Printer: "چاپگر",
      PLC: "PLC",
    }[value] || value
  );
}

function badgeClass(value) {
  return (
    {
      online: "bg-green-lt",
      synced: "bg-green-lt",
      resolved: "bg-azure-lt",
      skipped: "bg-secondary-lt",
      info: "bg-azure-lt",
      degraded: "bg-yellow-lt",
      pending: "bg-yellow-lt",
      warning: "bg-yellow-lt",
      offline: "bg-red-lt",
      error: "bg-red-lt",
      active: "bg-red-lt",
      critical: "bg-red-lt",
      demo: "bg-orange-lt",
      ok: "bg-green-lt",
    }[value] || "bg-secondary-lt"
  );
}

function statusDotClass(value) {
  return (
    {
      online: "status-green",
      synced: "status-green",
      resolved: "status-azure",
      degraded: "status-yellow",
      pending: "status-yellow",
      warning: "status-yellow",
      offline: "status-red",
      error: "status-red",
      active: "status-red",
      critical: "status-red",
    }[value] || "status-secondary"
  );
}

function pill(value) {
  return `<span class="badge ${badgeClass(value)}">${escapeHtml(faStatus(value))}</span>`;
}

function statusDot(value) {
  return `<span class="status ${statusDotClass(value)}"><span class="status-dot"></span>${escapeHtml(faStatus(value))}</span>`;
}

function mono(value) {
  return `<bdi class="mono" dir="ltr">${escapeHtml(value || "—")}</bdi>`;
}

function formatWhen(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return mono(String(value).replace("T", " ").slice(0, 19));
  const pad = (n) => String(n).padStart(2, "0");
  const text = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  return mono(text);
}

function currentTheme() {
  return document.documentElement.getAttribute("data-bs-theme") === "dark" ? "dark" : "light";
}

function setTheme(theme) {
  document.documentElement.setAttribute("data-bs-theme", theme);
  try {
    localStorage.setItem("tabler-theme", theme);
  } catch {
    /* private mode */
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (response.status === 401 && path !== "/api/login") {
    showLogin("نشست شما منقضی شده است. دوباره وارد شوید.");
    throw new Error("ورود به داشبورد لازم است.");
  }
  const text = await response.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!response.ok) {
    throw new Error(data.detail || data.message || "خطای سرور");
  }
  return data;
}

function closeMobileMenu() {
  const menu = $("#sidebar-menu");
  if (!menu) return;
  if (window.bootstrap?.Collapse) {
    bootstrap.Collapse.getOrCreateInstance(menu, { toggle: false }).hide();
  }
  menu.classList.remove("show");
  document.querySelectorAll('[data-bs-target="#sidebar-menu"]').forEach((btn) => {
    btn.classList.add("collapsed");
    btn.setAttribute("aria-expanded", "false");
  });
}

function setView(view) {
  state.view = view;
  document.querySelectorAll("#nav [data-view]").forEach((link) => {
    const active = link.dataset.view === view;
    link.classList.toggle("active", active);
    link.closest(".nav-item")?.classList.toggle("active", active);
  });
  const [title, sub] = titles[view];
  $("#page-title").textContent = title;
  $("#page-sub").textContent = sub;
  closeMobileMenu();
  render();
}

async function loadAll() {
  const params = new URLSearchParams();
  Object.entries(state.filters).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  const [mode, overview, devices, conflicts, collectors, zabbix] = await Promise.all([
    api("/api/mode"),
    api("/api/overview"),
    api(`/api/devices?${params.toString()}`),
    api("/api/conflicts"),
    api("/api/collectors"),
    api("/api/zabbix"),
  ]);
  state.mode = mode;
  state.overview = overview;
  state.devices = devices.items;
  state.conflicts = conflicts.items;
  state.collectors = collectors.items;
  state.zabbix = zabbix;
  const pillEl = $("#mode-pill");
  pillEl.textContent = mode.label;
  pillEl.className = `badge ${mode.demo ? "bg-orange-lt" : "bg-green-lt"}`;
  const headerStatus = $("#header-status");
  if (headerStatus) {
    headerStatus.className = `status ${mode.demo ? "status-yellow" : "status-green"}`;
    headerStatus.innerHTML = `<span class="status-dot ${mode.demo ? "" : "status-dot-animated"}"></span>${mode.demo ? "حالت نمونه" : "عملیاتی"}`;
  }
  const banner = $("#banner");
  if (mode.demo) {
    banner.textContent =
      "حالت نمونه فعال است: داده کارخانه نمونه آیریک تا وقتی کلکتور واقعی گزارش نفرستد نمایش داده می‌شود. زبیکس شما از قبل نصب است و این سامانه فقط به API آن وصل می‌شود.";
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
  render();
}

function render() {
  if (!state.overview) {
    viewEl.innerHTML = `<div class="card"><div class="card-body">در حال بارگذاری داشبورد…</div></div>`;
    return;
  }
  const renderers = {
    overview: renderOverview,
    inventory: renderInventory,
    conflicts: renderConflicts,
    zabbix: renderZabbix,
    collectors: renderCollectors,
    settings: renderSettings,
  };
  viewEl.innerHTML = renderers[state.view]();
  bindViewEvents();
}

function kpiCard(label, value, hint, extra = "") {
  return `
    <div class="col-sm-6 col-lg-3">
      <div class="card">
        <div class="card-body">
          <div class="subheader">${label}</div>
          <div class="h1 mb-1 kpi-value">${value}</div>
          <div class="text-secondary">${hint}</div>
          ${extra}
        </div>
      </div>
    </div>`;
}

function renderOverview() {
  const k = state.overview.kpis;
  const types = Object.entries(state.overview.by_type || {});
  const max = Math.max(1, ...types.map(([, n]) => n));
  const healthPct = k.devices ? Math.round((k.online / k.devices) * 100) : 0;
  const coverage = Number(k.zabbix_coverage || 0);
  return `
    <div class="row row-cards mb-3">
      ${kpiCard("تجهیزات کشف‌شده", k.devices, "موجودی فعلی سایت")}
      ${kpiCard(
        "سلامت تجهیزات",
        `${mono(k.online)} <span class="fs-4 text-secondary">آنلاین</span>`,
        `${k.offline} آفلاین · ${k.degraded} ناپایدار`,
        `<div class="progress progress-sm mt-3"><div class="progress-bar bg-green" style="width:${healthPct}%"></div></div>`
      )}
      ${kpiCard("تعارض IP فعال", k.conflicts, "نیاز به رسیدگی فوری")}
      ${kpiCard(
        "پوشش زبیکس",
        mono(`${k.zabbix_coverage}٪`),
        `${k.zabbix_synced} همگام، ${k.zabbix_pending} باقی‌مانده`,
        `<div class="progress progress-sm mt-3"><div class="progress-bar" style="width:${coverage}%"></div></div>`
      )}
    </div>
    <div class="row row-cards">
      <div class="col-lg-7">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">هشدارهای اخیر</h3>
          </div>
          <div class="card-body">
            <div class="d-flex flex-column gap-2">
              ${(state.overview.alerts || [])
                .map(
                  (alert) => `
                <div class="alert-row">
                  <div class="d-flex justify-content-between gap-2 align-items-start">
                    <strong>${escapeHtml(alert.title)}</strong>
                    ${pill(alert.severity)}
                  </div>
                  <div class="text-secondary mt-1">${escapeHtml(alert.message)}</div>
                  <div class="mt-1">${alert.device_ip ? mono(alert.device_ip) : ""}</div>
                </div>`
                )
                .join("") || `<div class="empty"><p class="empty-title">هشداری ثبت نشده است</p></div>`}
            </div>
          </div>
        </div>
      </div>
      <div class="col-lg-5">
        <div class="card mb-3">
          <div class="card-header">
            <h3 class="card-title">ترکیب تجهیزات</h3>
          </div>
          <div class="card-body">
            ${types
              .map(
                ([type, count]) => `
              <div class="mb-3">
                <div class="d-flex justify-content-between mb-1">
                  <span>${escapeHtml(faType(type))}</span>
                  <span class="text-secondary">${count}</span>
                </div>
                <div class="progress progress-sm">
                  <div class="progress-bar" style="width:${(count / max) * 100}%"></div>
                </div>
              </div>`
              )
              .join("")}
          </div>
        </div>
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">تعارض‌های فعال</h3>
          </div>
          <div class="list-group list-group-flush">
            ${(state.overview.conflicts || [])
              .map(
                (item) => `
              <div class="list-group-item">
                <div class="d-flex justify-content-between align-items-center">
                  <strong>${mono(item.ip)}</strong>
                  <span class="badge bg-red-lt">${item.mac_count} مک</span>
                </div>
                <div class="text-secondary small mt-1">${item.mac_count} مک آدرس متعارض</div>
              </div>`
              )
              .join("") || `<div class="list-group-item text-secondary">تعارض فعالی نیست.</div>`}
          </div>
        </div>
      </div>
    </div>`;
}

function renderInventory() {
  const f = state.filters;
  return `
    <div class="card mb-3">
      <div class="card-body">
        <div class="row g-2">
          <div class="col-md-4">
            <input class="form-control" id="filter-q" placeholder="جستجو: IP، MAC، نام، سازنده" value="${escapeHtml(f.q)}" />
          </div>
          <div class="col-md-2">
            <select class="form-select" id="filter-type">
              <option value="">همه انواع</option>
              ${["Switch", "Server", "Router", "AP", "Printer", "PLC"]
                .map((type) => `<option value="${type}" ${f.device_type === type ? "selected" : ""}>${faType(type)}</option>`)
                .join("")}
            </select>
          </div>
          <div class="col-md-2">
            <select class="form-select" id="filter-status">
              <option value="">همه وضعیت‌ها</option>
              ${["online", "offline", "degraded"]
                .map((status) => `<option value="${status}" ${f.status === status ? "selected" : ""}>${faStatus(status)}</option>`)
                .join("")}
            </select>
          </div>
          <div class="col-md-2">
            <select class="form-select" id="filter-zabbix">
              <option value="">وضعیت زبیکس</option>
              ${["synced", "pending", "error", "skipped"]
                .map((status) => `<option value="${status}" ${f.zabbix === status ? "selected" : ""}>${faStatus(status)}</option>`)
                .join("")}
            </select>
          </div>
          <div class="col-md-2">
            <button class="btn btn-outline-primary w-100" id="apply-filters" type="button">اعمال فیلتر</button>
          </div>
        </div>
      </div>
    </div>
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">فهرست تجهیزات</h3>
        <div class="card-actions text-secondary">${state.devices.length} مورد</div>
      </div>
      <div class="table-responsive">
        <table class="table card-table table-vcenter">
          <thead>
            <tr>
              <th>IP</th><th>MAC</th><th>سازنده</th><th>نام میزبان</th><th>نوع</th>
              <th>VLAN</th><th>سلامت</th><th>تأخیر</th><th>زبیکس</th><th>آخرین مشاهده</th><th></th>
            </tr>
          </thead>
          <tbody>
            ${state.devices
              .map(
                (device) => `
              <tr>
                <td>${mono(device.ip)}</td>
                <td>${mono(device.mac)}</td>
                <td>${escapeHtml(device.vendor)}</td>
                <td>${mono(device.hostname || "—")}</td>
                <td>${escapeHtml(faType(device.device_type))}</td>
                <td>${device.vlan ?? "—"}</td>
                <td>${statusDot(device.health_status)}</td>
                <td>${device.latency_ms == null ? "—" : mono(`${device.latency_ms} ms`)}</td>
                <td>${pill(device.zabbix_status)}</td>
                <td>${formatWhen(device.last_seen)}</td>
                <td>${
                  device.zabbix_status === "synced" || device.zabbix_status === "skipped"
                    ? `<span class="text-secondary">${device.zabbix_status === "synced" ? "ثبت شده" : "نیازی نیست"}</span>`
                    : `<button class="btn btn-sm btn-primary sync-one" data-id="${device.id}" type="button">افزودن به زبیکس</button>`
                }</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>`;
}

function renderConflicts() {
  if (!state.conflicts.length) {
    return `<div class="card"><div class="card-body"><div class="empty"><p class="empty-title">تعارض IP فعالی ثبت نشده است.</p></div></div></div>`;
  }
  return `<div class="row row-cards">
    ${state.conflicts
      .map(
        (item) => `
      <div class="col-12">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">${mono(item.ip)}</h3>
            <div class="card-actions d-flex gap-2 align-items-center">
              ${pill(item.status)}
              ${
                item.status === "active"
                  ? `<button class="btn btn-sm btn-outline-primary resolve" data-id="${item.id}" type="button">علامت رفع‌شده</button>`
                  : ""
              }
            </div>
          </div>
          <div class="card-body">
            <p class="text-secondary">${escapeHtml(item.notes || "چند MAC برای این IP دیده شده است.")}</p>
            <div class="d-flex flex-column gap-2">
              ${(item.claims || [])
                .map(
                  (claim) => `
                <div class="claim-row">
                  <div class="claim-main">
                    <span>${mono(claim.mac)}</span>
                    <span>${escapeHtml(claim.vendor || "Unknown")}</span>
                    <span>${mono(claim.hostname || "—")}</span>
                  </div>
                  <div class="text-secondary small claim-meta">
                    <span>${mono(claim.switch_port || "پورت نامشخص")}</span>
                    <span>${escapeHtml(claim.source || "")}</span>
                  </div>
                </div>`
                )
                .join("")}
            </div>
            <div class="text-secondary small mt-3">اولین مشاهده: ${formatWhen(item.first_seen)} · آخرین: ${formatWhen(item.last_seen)}</div>
          </div>
        </div>
      </div>`
      )
      .join("")}
  </div>`;
}

function renderZabbix() {
  const z = state.zabbix || {};
  return `
    <div class="row row-cards">
      <div class="col-lg-7">
        <div class="card">
          <div class="card-header"><h3 class="card-title">وضعیت اتصال</h3></div>
          <div class="card-body">
            <div class="datagrid">
              <div class="datagrid-item">
                <div class="datagrid-title">آدرس</div>
                <div class="datagrid-content">${z.url ? mono(z.url) : "<span class='text-secondary'>تنظیم نشده — همگام‌سازی نمونه</span>"}</div>
              </div>
              <div class="datagrid-item">
                <div class="datagrid-title">گروه پیش‌فرض</div>
                <div class="datagrid-content">${escapeHtml(z.default_hostgroup || "Discovered hosts")}</div>
              </div>
              <div class="datagrid-item">
                <div class="datagrid-title">توکن</div>
                <div class="datagrid-content">${z.token_set ? escapeHtml(z.token_hint) : "ثبت نشده"}</div>
              </div>
            </div>
            <div class="btn-list mt-3">
              <button class="btn btn-outline-secondary" id="test-zabbix" type="button">آزمون اتصال</button>
              <button class="btn btn-outline-secondary" id="preview-zabbix" type="button">پیش‌نمایش همگام‌سازی</button>
              <button class="btn btn-primary" id="sync-zabbix" type="button">همگام‌سازی همه</button>
            </div>
            <div id="zabbix-result" class="alert alert-info mt-3 mb-0">سرور زبیکس از قبل روی شبکه شما نصب است. این صفحه فقط به JSON-RPC API وصل می‌شود.</div>
          </div>
        </div>
      </div>
      <div class="col-lg-5">
        <div class="card">
          <div class="card-header"><h3 class="card-title">نگاشت نوع تجهیز به قالب</h3></div>
          <div class="table-responsive">
            <table class="table card-table table-vcenter">
              <tbody>
                ${Object.entries(z.templates || {})
                  .map(([type, name]) => `<tr><td>${escapeHtml(faType(type))}</td><td>${mono(name)}</td></tr>`)
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
    <div id="preview-box" class="mt-3"></div>`;
}

function renderCollectors() {
  return `
    <div class="row row-cards">
      ${state.collectors
        .map(
          (collector) => `
        <div class="col-12">
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">${escapeHtml(collector.name)}</h3>
              <div class="card-actions">${statusDot(collector.status === "online" ? "online" : "offline")}</div>
            </div>
            <div class="card-body">
              <div class="text-secondary mb-2">${escapeHtml(collector.site)} · ${mono(collector.hostname || "—")}</div>
              <div class="mb-2">ساب‌نت‌ها:
                ${(collector.subnets || []).map((item) => `<span class="badge bg-azure-lt subnet-chip">${mono(item)}</span>`).join("")}
              </div>
              <p>VLANها: ${(collector.vlans || []).map((vlan) => `${vlan.id} ${vlan.name || ""}`).join("، ") || "—"}</p>
              <p>SNMP: ${mono(collector.snmp_version)} · community ${collector.snmp_community_set ? "ثبت شده" : "ثبت نشده"}</p>
              <p class="text-secondary">آخرین اسکن: ${formatWhen(collector.last_scan_at)}</p>
              <div class="row g-2">
                <div class="col-12">
                  <label class="form-label">ساب‌نت‌ها (با ویرگول)</label>
                  <input class="form-control ltr subnet-input" data-id="${escapeHtml(collector.id)}" value="${escapeHtml((collector.subnets || []).join(", "))}" />
                </div>
                <div class="col-md-4">
                  <label class="form-label">نسخه SNMP</label>
                  <select class="form-select snmp-ver" data-id="${escapeHtml(collector.id)}">
                    <option value="2c" ${collector.snmp_version === "2c" ? "selected" : ""}>v2c</option>
                    <option value="3" ${collector.snmp_version === "3" ? "selected" : ""}>v3</option>
                  </select>
                </div>
                <div class="col-md-8">
                  <label class="form-label">Community</label>
                  <input class="form-control ltr community-input" data-id="${escapeHtml(collector.id)}" placeholder="در صورت تغییر وارد کنید" />
                </div>
              </div>
              <div class="btn-list mt-3">
                <button class="btn btn-primary scan-one" data-id="${escapeHtml(collector.id)}" type="button">اسکن درخواستی</button>
                <button class="btn btn-outline-secondary save-collector" data-id="${escapeHtml(collector.id)}" type="button">ذخیره پیکربندی</button>
              </div>
            </div>
          </div>
        </div>`
        )
        .join("")}
    </div>`;
}

function renderSettings() {
  const z = state.zabbix || {};
  const templates = z.templates || {};
  return `
    <div class="card">
      <div class="card-header"><h3 class="card-title">اتصال به زبیکس موجود</h3></div>
      <div class="card-body">
        <div class="row g-3">
          <div class="col-12">
            <label class="form-label">آدرس سرور زبیکس</label>
            <input id="z-url" class="form-control ltr" placeholder="https://zabbix.factory.local" value="${escapeHtml(z.url || "")}" />
          </div>
          <div class="col-md-6">
            <label class="form-label">توکن API</label>
            <input id="z-token" class="form-control ltr" type="password" placeholder="${z.token_set ? "برای حفظ توکن فعلی خالی بگذارید" : "Zabbix API token"}" />
          </div>
          <div class="col-md-6">
            <label class="form-label">گروه میزبان پیش‌فرض</label>
            <input id="z-group" class="form-control" value="${escapeHtml(z.default_hostgroup || "Discovered hosts")}" />
          </div>
          ${["Switch", "Router", "Server", "AP", "Printer", "PLC"]
            .map(
              (type) => `
            <div class="col-md-6">
              <label class="form-label">قالب ${faType(type)}</label>
              <input class="form-control tmpl ltr" data-type="${type}" value="${escapeHtml(templates[type] || "")}" />
            </div>`
            )
            .join("")}
        </div>
        <div class="btn-list mt-3">
          <button class="btn btn-primary" id="save-settings" type="button">ذخیره تنظیمات</button>
          <button class="btn btn-outline-secondary" id="test-zabbix" type="button">آزمون اتصال</button>
        </div>
        <p class="text-secondary mt-3 mb-0">زبیکس را دوباره نصب نکنید. فقط URL و توکن API سرور فعلی را وارد کنید. توکن در پاسخ API برنمی‌گردد.</p>
      </div>
    </div>`;
}

function bindViewEvents() {
  $("#apply-filters")?.addEventListener("click", async () => {
    state.filters.q = $("#filter-q").value;
    state.filters.device_type = $("#filter-type").value;
    state.filters.status = $("#filter-status").value;
    state.filters.zabbix = $("#filter-zabbix").value;
    await loadAll();
  });
  document.querySelectorAll(".sync-one").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const result = await api(`/api/devices/${btn.dataset.id}/sync`, { method: "POST" });
        toast(result.action === "exists" ? "میزبان از قبل در زبیکس بود." : "میزبان به زبیکس اضافه شد.");
        await loadAll();
      } catch (error) {
        toast(error.message);
      } finally {
        btn.disabled = false;
      }
    });
  });
  document.querySelectorAll(".resolve").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/conflicts/${btn.dataset.id}/resolve`, { method: "POST", body: JSON.stringify({}) });
      toast("تعارض رفع‌شده علامت خورد.");
      await loadAll();
    });
  });
  $("#test-zabbix")?.addEventListener("click", async () => {
    try {
      const result = await api("/api/zabbix/test", { method: "POST" });
      const box = $("#zabbix-result");
      if (box) box.textContent = result.message;
      toast(result.message);
    } catch (error) {
      toast(error.message);
    }
  });
  $("#preview-zabbix")?.addEventListener("click", async () => {
    const preview = await api("/api/zabbix/preview");
    $("#preview-box").innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">پیش‌نمایش: ${preview.create} ایجاد، ${preview.exists} موجود ${preview.simulated ? "(نمونه)" : ""}</h3>
        </div>
        <div class="table-responsive">
          <table class="table card-table table-vcenter">
            <thead><tr><th>IP</th><th>نام</th><th>نوع</th><th>اقدام</th><th>قالب</th></tr></thead>
            <tbody>
              ${preview.items
                .map(
                  (item) => `<tr>
                    <td>${mono(item.ip)}</td>
                    <td>${mono(item.hostname || "—")}</td>
                    <td>${escapeHtml(faType(item.device_type))}</td>
                    <td>${item.action === "create" ? "ایجاد" : "موجود"}</td>
                    <td>${mono(item.template || "—")}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>`;
  });
  $("#sync-zabbix")?.addEventListener("click", syncAll);
  $("#save-settings")?.addEventListener("click", async () => {
    const templates = {};
    document.querySelectorAll(".tmpl").forEach((input) => {
      templates[input.dataset.type] = input.value;
    });
    try {
      await api("/api/zabbix", {
        method: "PUT",
        body: JSON.stringify({
          url: $("#z-url").value,
          token: $("#z-token").value || null,
          default_hostgroup: $("#z-group").value,
          templates,
        }),
      });
      toast("تنظیمات زبیکس ذخیره شد.");
      await loadAll();
    } catch (error) {
      toast(error.message);
    }
  });
  document.querySelectorAll(".scan-one").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const result = await api(`/api/collectors/${btn.dataset.id}/scan`, { method: "POST" });
      toast(result.message);
      await loadAll();
    });
  });
  document.querySelectorAll(".save-collector").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.id;
      const subnets = document.querySelector(`.subnet-input[data-id="${id}"]`).value.split(",").map((s) => s.trim()).filter(Boolean);
      const snmp_version = document.querySelector(`.snmp-ver[data-id="${id}"]`).value;
      const community = document.querySelector(`.community-input[data-id="${id}"]`).value;
      await api(`/api/collectors/${id}`, {
        method: "PUT",
        body: JSON.stringify({
          subnets,
          snmp_version,
          snmp_community: community || null,
        }),
      });
      toast("پیکربندی کلکتور ذخیره شد.");
      await loadAll();
    });
  });
}

async function syncAll() {
  try {
    const result = await api("/api/devices/sync-all", { method: "POST" });
    toast(`همگام‌سازی انجام شد: ${result.created} ایجاد، ${result.exists} موجود`);
    await loadAll();
  } catch (error) {
    toast(error.message);
  }
}

document.querySelectorAll("#nav [data-view]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    setView(link.dataset.view);
  });
});
$("#refresh-btn").addEventListener("click", () => loadAll().catch((error) => toast(error.message)));
$("#sync-all-btn").addEventListener("click", syncAll);
$("#theme-toggle")?.addEventListener("click", () => {
  setTheme(currentTheme() === "dark" ? "light" : "dark");
});

function showLogin(message = "") {
  $("#login-screen")?.classList.remove("hidden");
  $("#app-shell")?.classList.add("hidden");
  const errorEl = $("#login-error");
  if (errorEl) {
    errorEl.textContent = message;
    errorEl.classList.toggle("hidden", !message);
  }
}

function showApp() {
  $("#login-screen")?.classList.add("hidden");
  $("#app-shell")?.classList.remove("hidden");
}

async function ensureSession() {
  const session = await api("/api/session");
  if (!session.authenticated) {
    showLogin();
    return false;
  }
  showApp();
  return true;
}

$("#login-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/api/login", { method: "POST", body: JSON.stringify({ token: $("#dashboard-token").value }) });
    $("#dashboard-token").value = "";
    showLogin();
    showApp();
    await loadAll();
  } catch (error) {
    showLogin(error.message);
  }
});

$("#logout-btn")?.addEventListener("click", async () => {
  try {
    await api("/api/logout", { method: "POST" });
  } catch {
    /* session already gone */
  }
  showLogin();
});

ensureSession()
  .then((ok) => (ok ? loadAll() : null))
  .catch((error) => {
    showLogin(error.message);
  });
