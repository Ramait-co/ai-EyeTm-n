from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server"
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(ROOT / "collector"))

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["DEMO_MODE"] = "auto"
os.environ["DATA_DIR"] = str(ROOT / "data")
os.environ["STATIC_DIR"] = str(ROOT / "public")
os.environ["DEMO_PATH"] = str(ROOT / "data" / "demo-factory.json")
os.environ["COLLECTOR_TOKEN"] = "test-collector-token"
os.environ.pop("ZABBIX_URL", None)
os.environ.pop("ZABBIX_API_TOKEN", None)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")

    # Reload modules so each test gets a fresh engine bound to the temp database.
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]

    import app.config as config

    config.DATABASE_URL = f"sqlite:///{db_path}"
    config.DATA_DIR = tmp_path
    config.DEMO_MODE = "auto"
    config.COLLECTOR_TOKEN = "test-collector-token"
    config.DEMO_PATH = ROOT / "data" / "demo-factory.json"
    config.STATIC_DIR = ROOT / "public"

    import app.db as db

    db.DATABASE_URL = config.DATABASE_URL
    db.engine = db.create_engine(config.DATABASE_URL, future=True, connect_args={"check_same_thread": False})
    db.SessionLocal.configure(bind=db.engine)
    db.Base.metadata.drop_all(db.engine)
    db.Base.metadata.create_all(db.engine)

    import app.main as main

    main.STATIC_DIR = ROOT / "public"
    with TestClient(main.app) as test_client:
        yield test_client
