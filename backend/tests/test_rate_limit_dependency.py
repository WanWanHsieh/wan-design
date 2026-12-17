"""Integration test for the FastAPI dependency (no database; a tiny app uses the real dependencies)."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.api import rate_limit
from app.api.rate_limit import auth_rate_limit, order_lookup_rate_limit, refresh_rate_limit
from app.core.config import settings


@pytest.fixture()
def client():
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"]
    )

    @app.post("/login", dependencies=[Depends(auth_rate_limit)])
    def login() -> dict:
        return {"ok": True}

    @app.post("/refresh", dependencies=[Depends(refresh_rate_limit)])
    def refresh() -> dict:
        return {"ok": True}

    @app.get("/lookup", dependencies=[Depends(order_lookup_rate_limit)])
    def lookup() -> dict:
        return {"ok": True}

    rate_limit.limiter.reset()
    yield TestClient(app)
    rate_limit.limiter.reset()


def ip(addr: str) -> dict:
    return {"X-Forwarded-For": addr}


def test_login_blocked_after_ten_with_429_retry_after_and_detail(client):
    for _ in range(10):
        assert client.post("/login", headers=ip("203.0.113.7")).status_code == 200
    r = client.post("/login", headers=ip("203.0.113.7"))
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0
    assert "稍後再試" in r.json()["detail"]


def test_other_ip_is_not_affected(client):
    for _ in range(11):
        client.post("/login", headers=ip("203.0.113.7"))
    assert client.post("/login", headers=ip("203.0.113.8")).status_code == 200


def test_spoofed_left_entry_does_not_dodge_the_limit(client):
    for i in range(10):
        client.post("/login", headers=ip(f"9.9.9.{i}, 203.0.113.7"))
    assert client.post("/login", headers=ip("1.2.3.4, 203.0.113.7")).status_code == 429


def test_refresh_has_its_own_bucket(client):
    for _ in range(11):
        client.post("/login", headers=ip("203.0.113.7"))
    assert client.post("/login", headers=ip("203.0.113.7")).status_code == 429
    assert client.post("/refresh", headers=ip("203.0.113.7")).status_code == 200


def test_429_carries_cors_header_so_browser_can_read_detail(client):
    for _ in range(11):
        r = client.post("/login", headers={**ip("203.0.113.7"), "Origin": "http://localhost:5173"})
    assert r.status_code == 429
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_disabled_flag_turns_limiting_off(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    for _ in range(30):
        assert client.post("/login", headers=ip("203.0.113.7")).status_code == 200


def test_xff_from_right_setting_picks_second_entry(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_XFF_FROM_RIGHT", 2)
    # Different shared last hop, same real visitor -> same bucket.
    for i in range(10):
        client.post("/login", headers=ip(f"203.0.113.7, 172.70.0.{i}"))
    assert client.post("/login", headers=ip("203.0.113.7, 172.70.9.9")).status_code == 429
