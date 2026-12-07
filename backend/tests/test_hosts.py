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


@pytest.fixture(autouse=True)
def _default_hosts(monkeypatch: pytest.MonkeyPatch, _allow_test_client_host: None) -> None:
 monkeypatch.delenv("VIGILO_ALLOWED_HOSTS")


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


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "localhost:5173", "localhost"])
def test_local_hosts_are_accepted(tmp_path: Path, host: str) -> None:
 with TestClient(_app(tmp_path), base_url=f"http://{host}") as client:
     assert client.get("/api/health").status_code == 200
     with client.websocket_connect(f"ws://{host}/ws/events") as ws:
         assert ws.receive_json()["type"] == "status"


@pytest.mark.parametrize("host", ["evil.example:8000", "localhost.evil.example", "192.168.1.20:8000"])
def test_rebound_host_is_refused_even_without_origin(tmp_path: Path, host: str) -> None:
 """DNS rebinding: evil.example resolves to 127.0.0.1, so its GETs are same-origin and carry no Origin."""
 with TestClient(_app(tmp_path), base_url=f"http://{host}") as client:
     assert client.get("/api/incidents").status_code == 400
     assert client.get("/api/video_feed?once=true").status_code == 400
     with pytest.raises(WebSocketDisconnect):
         with client.websocket_connect(f"ws://{host}/ws/events"):
             pass


def test_hosts_come_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.setenv("VIGILO_ALLOWED_HOSTS", "shop.local, 10.0.0.5")
 app = _app(tmp_path)
 for host, status in (("shop.local:8000", 200), ("10.0.0.5", 200), ("localhost:8000", 400)):
     with TestClient(app, base_url=f"http://{host}") as client:
         assert client.get("/api/health").status_code == status


def test_empty_env_keeps_the_local_hosts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.setenv("VIGILO_ALLOWED_HOSTS", " ")
 with TestClient(_app(tmp_path), base_url="http://evil.example") as client:
     assert client.get("/api/health").status_code == 400
