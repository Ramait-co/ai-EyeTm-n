from __future__ import annotations

import hashlib
import hmac

from fastapi import Request

COOKIE_NAME = "itman_dash"
PUBLIC_API_PATHS = {"/api/health", "/api/login", "/api/session"}


def tokens_match(provided: str | None, expected: str | None) -> bool:
    if not provided or not expected:
        return False
    left = hashlib.sha256(provided.encode("utf-8")).digest()
    right = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(left, right)


def request_dashboard_token(request: Request) -> str:
    cookie = request.cookies.get(COOKIE_NAME) or ""
    header = request.headers.get("authorization") or ""
    bearer = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else ""
    return cookie or bearer


def is_collector_api(path: str) -> bool:
    return path.startswith("/api/collector/")


def is_public_path(path: str) -> bool:
    if path in PUBLIC_API_PATHS:
        return True
    if is_collector_api(path):
        return True
    return not path.startswith("/api/")
