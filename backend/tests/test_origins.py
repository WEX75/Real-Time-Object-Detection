from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.clock import FakeClock
from app.main import create_app
from app.notify import FakeNotifier
from app.tracker import FakeTracker
from app.video import FakeSource

FOREIGN = {"origin": "http://evil.example"}


def _app(tmp_path: Path) -> FastAPI:
 return create_app(
     source=FakeSource(),
     tracker=FakeTracker(),
     db_path=tmp_path / "vigilo.db",
     clock=FakeClock(),
     notifier=FakeNotifier(),
     snapshot_dir=tmp_path / "snaps",
     auto_start=False,
 )


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.delenv("VIGILO_CORS_ORIGINS", raising=False)


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_frontend_origins_are_allowed(tmp_path: Path, origin: str) -> None:
 with TestClient(_app(tmp_path)) as client:
     response = client.get("/api/health", headers={"origin": origin})
     assert response.status_code == 200
     assert response.headers["access-control-allow-origin"] == origin

     preflight = client.options(
         "/api/arming",
         headers={
             "origin": origin,
             "access-control-request-method": "PUT",
             "access-control-request-headers": "content-type",
         },
     )
     assert preflight.status_code == 200

     with client.websocket_connect("/ws/events", headers={"origin": origin}) as ws:
         assert ws.receive_json()["type"] == "status"


def test_foreign_origin_is_refused(tmp_path: Path) -> None:
 with TestClient(_app(tmp_path)) as client:
     response = client.get("/api/health", headers=FOREIGN)
     assert response.status_code == 403
     assert "access-control-allow-origin" not in response.headers

     preflight = client.options("/api/arming", headers={**FOREIGN, "access-control-request-method": "PUT"})
     assert preflight.status_code == 403


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://localhost:5173.evil.example"])
def test_foreign_origin_cannot_change_state(tmp_path: Path, origin: str) -> None:
 """A plain POST needs no preflight, so CORS headers alone would not stop it."""
 with TestClient(_app(tmp_path)) as client:
     zone = {"name": "Intrare", "kind": "forbidden", "rect": [0.1, 0.1, 0.5, 0.5]}
     assert client.post("/api/zones", json=zone, headers={"origin": origin}).status_code == 403
     assert client.get("/api/zones").json() == []


def test_foreign_origin_cannot_open_the_websocket(tmp_path: Path) -> None:
 with TestClient(_app(tmp_path)) as client:
     with pytest.raises(WebSocketDisconnect):
         with client.websocket_connect("/ws/events", headers=FOREIGN):
             pass


def test_requests_without_origin_still_work(tmp_path: Path) -> None:
 with TestClient(_app(tmp_path)) as client:
     assert client.get("/api/health").status_code == 200


def test_origins_come_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.setenv("VIGILO_CORS_ORIGINS", "http://shop.local:8080/, http://10.0.0.5")
 with TestClient(_app(tmp_path)) as client:
     for origin in ("http://shop.local:8080", "http://10.0.0.5"):
         assert client.get("/api/health", headers={"origin": origin}).status_code == 200
     assert client.get("/api/health", headers={"origin": "http://localhost:5173"}).status_code == 403


def test_empty_env_keeps_the_default_origins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.setenv("VIGILO_CORS_ORIGINS", " ")
 with TestClient(_app(tmp_path)) as client:
     assert client.get("/api/health", headers={"origin": "http://localhost:5173"}).status_code == 200
     assert client.get("/api/health", headers=FOREIGN).status_code == 403
