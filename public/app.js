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
  const el = $("#toast");
  el.textContent = message;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 2800);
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

function pill(value) {
  return `<span class="pill ${escapeHtml(value)}">${escapeHtml(faStatus(value))}</span>`;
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

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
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

function setView(view) {
  state.view = view;
  document.querySelectorAll("#nav button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === view);
  });
  const [title, sub] = titles[view];
  $("#page-title").textContent = title;
  $("#page-sub").textContent = sub;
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
  pillEl.className = `pill ${mode.demo ? "demo" : "ok"}`;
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
    viewEl.innerHTML = `<div class="card">در حال بارگذاری داشبورد…</div>`;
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

function renderOverview() {
  const k = state.overview.kpis;
  const types = Object.entries(state.overview.by_type || {});
  const max = Math.max(1, ...types.map(([, n]) => n));
  return `
    <div class="kpis">
      <div class="kpi"><span>تجهیزات کشف‌شده</span><strong>${k.devices}</strong><em>موجودی فعلی سایت</em></div>
      <div class="kpi"><span>سلامت تجهیزات</span><strong>${mono(k.online)} <small>آنلاین</small></strong><em>${k.offline} آفلاین · ${k.degraded} ناپایدار</em></div>
      <div class="kpi"><span>تعارض IP فعال</span><strong>${k.conflicts}</strong><em>نیاز به رسیدگی فوری</em></div>
      <div class="kpi"><span>پوشش زبیکس</span><strong>${mono(`${k.zabbix_coverage}٪`)}</strong><em>${k.zabbix_synced} همگام، ${k.zabbix_pending} باقی‌مانده</em></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h2>هشدارهای اخیر</h2>
        <div class="alert-list">
          ${(state.overview.alerts || [])
            .map(
              (alert) => `
            <div class="alert">
              <strong>${escapeHtml(alert.title)}</strong>
              <div class="muted">${escapeHtml(alert.message)}</div>
              <div>${alert.device_ip ? mono(alert.device_ip) : ""} ${pill(alert.severity)}</div>
            </div>`
            )
            .join("")}
        </div>
      </div>
      <div class="card">
        <h2>ترکیب تجهیزات</h2>
        <div class="type-bars">
          ${types
            .map(
              ([type, count]) => `
            <div class="bar-row">
              <span>${escapeHtml(faType(type))}</span>
              <div class="bar"><i style="width:${(count / max) * 100}%"></i></div>
              <span>${count}</span>
            </div>`
            )
            .join("")}
        </div>
        <h2 style="margin-top:18px">تعارض‌های فعال</h2>
        <div class="conflict-list">
          ${(state.overview.conflicts || [])
            .map(
              (item) => `
            <div class="conflict">
              <strong>${mono(item.ip)}</strong>
              <div class="muted">${item.mac_count} مک آدرس متعارض</div>
            </div>`
            )
            .join("")}
        </div>
      </div>
    </div>`;
}

function renderInventory() {
  const f = state.filters;
  return `
    <div class="toolbar">
      <input id="filter-q" placeholder="جستجو: IP، MAC، نام، سازنده" value="${escapeHtml(f.q)}" />
      <select id="filter-type">
        <option value="">همه انواع</option>
        ${["Switch", "Server", "Router", "AP", "Printer", "PLC"]
          .map((type) => `<option value="${type}" ${f.device_type === type ? "selected" : ""}>${faType(type)}</option>`)
          .join("")}
      </select>
      <select id="filter-status">
        <option value="">همه وضعیت‌ها</option>
        ${["online", "offline", "degraded"]
          .map((status) => `<option value="${status}" ${f.status === status ? "selected" : ""}>${faStatus(status)}</option>`)
          .join("")}
      </select>
      <select id="filter-zabbix">
        <option value="">وضعیت زبیکس</option>
        ${["synced", "pending", "error", "skipped"]
          .map((status) => `<option value="${status}" ${f.zabbix === status ? "selected" : ""}>${faStatus(status)}</option>`)
          .join("")}
      </select>
      <button class="btn ghost" id="apply-filters">اعمال فیلتر</button>
    </div>
    <div class="table-wrap">
      <table>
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
              <td>${pill(device.health_status)}</td>
              <td>${device.latency_ms == null ? "—" : mono(`${device.latency_ms} ms`)}</td>
              <td>${pill(device.zabbix_status)}</td>
              <td>${formatWhen(device.last_seen)}</td>
              <td>${
                device.zabbix_status === "synced" || device.zabbix_status === "skipped"
                  ? `<span class="muted">${device.zabbix_status === "synced" ? "ثبت شده" : "نیازی نیست"}</span>`
                  : `<button class="btn small teal sync-one" data-id="${device.id}">افزودن به زبیکس</button>`
              }</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

function renderConflicts() {
  if (!state.conflicts.length) {
    return `<div class="card">تعارض IP فعالی ثبت نشده است.</div>`;
  }
  return `<div class="conflict-list">
    ${state.conflicts
      .map(
        (item) => `
      <div class="card conflict">
        <div style="display:flex;justify-content:space-between;gap:12px;align-items:center">
          <div>
            <strong>${mono(item.ip)}</strong>
            <div class="muted">${escapeHtml(item.notes || "چند MAC برای این IP دیده شده است.")}</div>
          </div>
          <div>${pill(item.status)} ${
            item.status === "active"
              ? `<button class="btn small resolve" data-id="${item.id}">علامت رفع‌شده</button>`
              : ""
          }</div>
        </div>
        <div class="claims">
          ${(item.claims || [])
            .map(
              (claim) => `
            <div class="claim">
              <div>${mono(claim.mac)} · ${escapeHtml(claim.vendor || "Unknown")} · ${mono(claim.hostname || "—")}</div>
              <div class="muted">${mono(claim.switch_port || "پورت نامشخص")} · ${escapeHtml(claim.source || "")}</div>
            </div>`
            )
            .join("")}
        </div>
        <div class="muted" style="margin-top:8px">اولین مشاهده: ${formatWhen(item.first_seen)} · آخرین: ${formatWhen(item.last_seen)}</div>
      </div>`
      )
      .join("")}
  </div>`;
}

function renderZabbix() {
  const z = state.zabbix || {};
  return `
    <div class="grid-2">
      <div class="card">
        <h2>وضعیت اتصال</h2>
        <p>آدرس: ${z.url ? mono(z.url) : "<span class='muted'>تنظیم نشده — همگام‌سازی نمونه</span>"}</p>
        <p>گروه پیش‌فرض: ${escapeHtml(z.default_hostgroup || "Discovered hosts")}</p>
        <p>توکن: ${z.token_set ? escapeHtml(z.token_hint) : "ثبت نشده"}</p>
        <div class="toolbar">
          <button class="btn ghost" id="test-zabbix">آزمون اتصال</button>
          <button class="btn ghost" id="preview-zabbix">پیش‌نمایش همگام‌سازی</button>
          <button class="btn" id="sync-zabbix">همگام‌سازی همه</button>
        </div>
        <div id="zabbix-result" class="muted">سرور زبیکس از قبل روی شبکه شما نصب است. این صفحه فقط به JSON-RPC API وصل می‌شود.</div>
      </div>
      <div class="card">
        <h2>نگاشت نوع تجهیز به قالب</h2>
          ${Object.entries(z.templates || {})
          .map(([type, name]) => `<p>${escapeHtml(faType(type))}: ${mono(name)}</p>`)
          .join("")}
      </div>
    </div>
    <div id="preview-box"></div>`;
}

function renderCollectors() {
  return `
    <div class="conflict-list">
      ${state.collectors
        .map(
          (collector) => `
        <div class="card">
          <div style="display:flex;justify-content:space-between;gap:12px">
            <div>
              <strong>${escapeHtml(collector.name)}</strong>
              <div class="muted">${escapeHtml(collector.site)} · ${escapeHtml(collector.hostname || "")}</div>
            </div>
            <div>${pill(collector.status === "online" ? "online" : "offline")}</div>
          </div>
          <p>ساب‌نت‌ها:</p>
          <div class="subnet-list">${(collector.subnets || []).map((item) => `<span class="chip">${mono(item)}</span>`).join("")}</div>
          <p>VLANها: ${(collector.vlans || []).map((vlan) => `${vlan.id} ${vlan.name || ""}`).join("، ") || "—"}</p>
          <p>SNMP: ${mono(collector.snmp_version)} · community ${collector.snmp_community_set ? "ثبت شده" : "ثبت نشده"}</p>
          <p class="muted">آخرین اسکن: ${formatWhen(collector.last_scan_at)}</p>
          <div class="form-grid" style="margin:12px 0">
            <label class="full">ساب‌نت‌ها (با ویرگول)
              <input class="ltr subnet-input" data-id="${escapeHtml(collector.id)}" value="${escapeHtml((collector.subnets || []).join(", "))}" />
            </label>
            <label>نسخه SNMP
              <select class="snmp-ver" data-id="${escapeHtml(collector.id)}">
                <option value="2c" ${collector.snmp_version === "2c" ? "selected" : ""}>v2c</option>
                <option value="3" ${collector.snmp_version === "3" ? "selected" : ""}>v3</option>
              </select>
            </label>
            <label>Community
              <input class="ltr community-input" data-id="${escapeHtml(collector.id)}" placeholder="در صورت تغییر وارد کنید" />
            </label>
          </div>
          <div class="toolbar">
            <button class="btn teal scan-one" data-id="${escapeHtml(collector.id)}">اسکن درخواستی</button>
            <button class="btn ghost save-collector" data-id="${escapeHtml(collector.id)}">ذخیره پیکربندی</button>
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
      <h2>اتصال به زبیکس موجود</h2>
      <div class="form-grid">
        <label class="full">آدرس سرور زبیکس
          <input id="z-url" class="ltr" placeholder="https://zabbix.factory.local" value="${escapeHtml(z.url || "")}" />
        </label>
        <label>توکن API
          <input id="z-token" class="ltr" type="password" placeholder="${z.token_set ? "برای حفظ توکن فعلی خالی بگذارید" : "Zabbix API token"}" />
        </label>
        <label>گروه میزبان پیش‌فرض
          <input id="z-group" value="${escapeHtml(z.default_hostgroup || "Discovered hosts")}" />
        </label>
        ${["Switch", "Router", "Server", "AP", "Printer", "PLC"]
          .map(
            (type) => `
          <label>قالب ${faType(type)}
            <input class="tmpl ltr" data-type="${type}" value="${escapeHtml(templates[type] || "")}" />
          </label>`
          )
          .join("")}
      </div>
      <div class="toolbar" style="margin-top:14px">
        <button class="btn" id="save-settings">ذخیره تنظیمات</button>
        <button class="btn ghost" id="test-zabbix">آزمون اتصال</button>
      </div>
      <p class="muted">زبیکس را دوباره نصب نکنید. فقط URL و توکن API سرور فعلی را وارد کنید. توکن در پاسخ API برنمی‌گردد.</p>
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
      <div class="card" style="margin-top:12px">
        <h2>پیش‌نمایش: ${preview.create} ایجاد، ${preview.exists} موجود ${preview.simulated ? "(نمونه)" : ""}</h2>
        <div class="table-wrap"><table>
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
        </table></div>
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

document.querySelectorAll("#nav button").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});
$("#refresh-btn").addEventListener("click", () => loadAll().catch((error) => toast(error.message)));
$("#sync-all-btn").addEventListener("click", syncAll);

loadAll().catch((error) => {
  viewEl.innerHTML = `<div class="card">بارگذاری داشبورد ناموفق بود: ${escapeHtml(error.message)}</div>`;
});
