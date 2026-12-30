from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", ROOT / "public"))
DEMO_PATH = Path(os.getenv("DEMO_PATH", ROOT / "data" / "demo-factory.json"))

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'itman.db'}")
ZABBIX_URL = os.getenv("ZABBIX_URL", "").strip()
ZABBIX_API_TOKEN = os.getenv("ZABBIX_API_TOKEN", "").strip()
ZABBIX_DEFAULT_HOSTGROUP = os.getenv("ZABBIX_DEFAULT_HOSTGROUP", "Discovered hosts")
COLLECTOR_TOKEN = os.getenv("COLLECTOR_TOKEN", "").strip()
DASHBOARD_TOKEN = os.getenv("DASHBOARD_TOKEN", "").strip()
DEMO_MODE = os.getenv("DEMO_MODE", "auto").strip().lower()
HOST = os.getenv("HOST", "0.0.0.0").strip() or "0.0.0.0"
PORT = int(os.getenv("PORT", "8000"))
SSL_CERTFILE = os.getenv("SSL_CERTFILE", "").strip()
SSL_KEYFILE = os.getenv("SSL_KEYFILE", "").strip()
