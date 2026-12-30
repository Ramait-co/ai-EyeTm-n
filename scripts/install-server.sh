#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker نصب نیست. ابتدا Docker Engine و افزونه Compose را نصب کنید."
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "فایل .env از روی نمونه ساخته شد. قبل از ادامه توکن‌ها و آدرس زبیکس را ویرایش کنید."
fi

rand_token() {
  python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(24))
PY
}

set_env() {
  local key="$1"
  local value="$2"
  if grep -q "^${key}=" .env; then
    sed -i "s|^${key}=.*|${key}=${value}|" .env
  else
    printf '\n%s=%s\n' "$key" "$value" >> .env
  fi
}

current_collector="$(grep '^COLLECTOR_TOKEN=' .env | cut -d= -f2- || true)"
current_dashboard="$(grep '^DASHBOARD_TOKEN=' .env | cut -d= -f2- || true)"

if [[ -z "$current_collector" || "$current_collector" == "change-me-collector-token" ]]; then
  set_env COLLECTOR_TOKEN "$(rand_token)"
fi
if [[ -z "$current_dashboard" || "$current_dashboard" == "change-me-dashboard-token" ]]; then
  set_env DASHBOARD_TOKEN "$(rand_token)"
fi

mkdir -p certs
docker compose --profile server up -d --build

echo
echo "سرور مرکزی بالا آمد."
echo "داشبورد: http://SERVER_IP:8000"
echo "COLLECTOR_TOKEN=$(grep '^COLLECTOR_TOKEN=' .env | cut -d= -f2-)"
echo "DASHBOARD_TOKEN=$(grep '^DASHBOARD_TOKEN=' .env | cut -d= -f2-)"
echo "این دو توکن را در محل امن نگه دارید. توکن داشبورد برای ورود اپراتور است."
