"""Health, Prometheus, WebSocket push, rate limiting and request logging."""

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.middleware.rate_limit import build_limiter, install_rate_limiting
from app.middleware.request_logging import RequestLoggingMiddleware
from app.services.realtime import ConnectionManager


def test_health_reports_database(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}


def test_health_reports_unavailable_database(client, mocker):
    mocker.patch("sqlalchemy.orm.Session.execute", side_effect=RuntimeError("db down"))
    resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json()["database"] == "unavailable"


def test_prometheus_metrics_exposed(client):
    client.get("/health")
    body = client.get("/metrics").text
    assert "http_requests_total" in body


def test_request_id_is_echoed(client):
    assert client.get("/health", headers={"X-Request-ID": "abc123"}).headers["X-Request-ID"] == "abc123"
    assert len(client.get("/health").headers["X-Request-ID"]) == 32


def test_websocket_rejects_bad_token(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/v1/ws/device-status?token=bad") as ws:
            ws.receive_text()
    assert exc.value.code == 1008


def test_websocket_receives_status_change_from_ingestion(client, headers, device_id):
    token = headers["Authorization"].removeprefix("Bearer ")
    with client.websocket_connect(f"/api/v1/ws/device-status?token={token}") as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
        client.post(f"/api/v1/monitoring/devices/{device_id}/metrics", json={"is_reachable": True}, headers=headers)
        event = ws.receive_json()
    assert event["event"] == "device_status_changed"
    assert (event["previous_status"], event["status"]) == ("unknown", "online")


def test_broadcast_drops_dead_connections():
    class Dead:
        async def send_json(self, _):
            raise RuntimeError("closed")

    class Alive:
        def __init__(self):
            self.sent = []

        async def send_json(self, message):
            self.sent.append(message)

    mgr = ConnectionManager()
    alive, dead = Alive(), Dead()
    mgr.active = {alive, dead}
    assert asyncio.run(mgr.broadcast({"x": 1})) == 1
    assert mgr.active == {alive}
    assert alive.sent == [{"x": 1}]


def test_rate_limit_returns_429():
    app = FastAPI()
    install_rate_limiting(app, build_limiter("2/minute"))
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    with TestClient(app) as c:
        codes = [c.get("/ping").status_code for _ in range(3)]
    assert codes == [200, 200, 429]
