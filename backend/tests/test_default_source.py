import logging
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.clock import FakeClock
from app.main import create_app
from app.notify import FakeNotifier
from app.schemas import SourceConfig
from app.tracker import FakeTracker
from app.video import FakeSource, source_config_from_env


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.delenv("VIGILO_SOURCE_KIND", raising=False)
 monkeypatch.delenv("VIGILO_SOURCE_URI", raising=False)


def _app(tmp_path: Path, opened: list[SourceConfig]):
 def factory(config: SourceConfig) -> FakeSource:
     opened.append(config)
     source = FakeSource([np.zeros((480, 640, 3), dtype=np.uint8)], uri=config.uri)
     source.kind = config.kind
     return source

 return create_app(
     tracker=FakeTracker(),
     db_path=tmp_path / "vigilo.db",
     clock=FakeClock(),
     notifier=FakeNotifier(),
     snapshot_dir=tmp_path / "snaps",
     source_factory=factory,
     auto_start=False,
 )


def test_env_defaults_to_device_zero(monkeypatch: pytest.MonkeyPatch) -> None:
 assert source_config_from_env() == SourceConfig(kind="device", uri="0")

 monkeypatch.setenv("VIGILO_SOURCE_KIND", "")
 monkeypatch.setenv("VIGILO_SOURCE_URI", " ")
 assert source_config_from_env() == SourceConfig(kind="device", uri="0")


def test_env_values_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
 monkeypatch.setenv("VIGILO_SOURCE_KIND", "file")
 monkeypatch.setenv("VIGILO_SOURCE_URI", "demo.mp4")
 assert source_config_from_env() == SourceConfig(kind="file", uri="demo.mp4")


@pytest.mark.parametrize(("kind", "uri"), [("usb", "0"), ("rtsp", ""), ("file", "")])
def test_invalid_env_is_rejected(monkeypatch: pytest.MonkeyPatch, kind: str, uri: str) -> None:
 monkeypatch.setenv("VIGILO_SOURCE_KIND", kind)
 monkeypatch.setenv("VIGILO_SOURCE_URI", uri)
 with pytest.raises(ValueError):
     source_config_from_env()


def test_app_starts_from_env_without_saving_it(tmp_path: Path) -> None:
 opened: list[SourceConfig] = []
 app = _app(tmp_path, opened)
 with TestClient(app) as client:
     assert opened == [SourceConfig(kind="device", uri="0")]
     assert client.get("/api/source").json() == {"kind": "device", "uri": "0"}
     assert app.state.pipeline.settings.get_source() is None


def test_saved_source_wins_over_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
 with TestClient(_app(tmp_path, [])) as client:
     assert client.put("/api/source", json={"kind": "file", "uri": "saved.mp4"}).status_code == 200

 monkeypatch.setenv("VIGILO_SOURCE_KIND", "device")
 monkeypatch.setenv("VIGILO_SOURCE_URI", "1")
 opened: list[SourceConfig] = []
 with TestClient(_app(tmp_path, opened)):
     assert opened == [SourceConfig(kind="file", uri="saved.mp4")]


def test_bad_env_does_not_stop_the_app_or_leak_the_uri(
 tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
 monkeypatch.setenv("VIGILO_SOURCE_KIND", "usb")
 monkeypatch.setenv("VIGILO_SOURCE_URI", "rtsp://user:secret@cam/live/ch0")
 with caplog.at_level(logging.DEBUG), TestClient(_app(tmp_path, [])) as client:
     assert client.get("/api/health").json()["source"] is None
 assert "VIGILO_SOURCE_KIND" in caplog.text
 assert "secret" not in caplog.text
