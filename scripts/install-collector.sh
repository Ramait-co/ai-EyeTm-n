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
  echo "فایل .env ساخته شد. CENTRAL_SERVER_URL و COLLECTOR_TOKEN را مطابق سرور مرکزی تنظیم کنید."
  exit 1
fi

token="$(grep '^COLLECTOR_TOKEN=' .env | cut -d= -f2- || true)"
server="$(grep '^CENTRAL_SERVER_URL=' .env | cut -d= -f2- || true)"
if [[ -z "$token" || "$token" == "change-me-collector-token" ]]; then
  echo "COLLECTOR_TOKEN را برابر توکن سرور مرکزی قرار دهید."
  exit 1
fi
if [[ -z "$server" || "$server" == "http://SERVER_IP:8000" ]]; then
  echo "CENTRAL_SERVER_URL را به آدرس واقعی سرور مرکزی تغییر دهید."
  exit 1
fi

docker compose --profile collector up -d --build
echo "کلکتور سایت بالا آمد و باید گزارش را به ${server} بفرستد."
