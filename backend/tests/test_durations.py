from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.clock import FakeClock
from app.durations import format_duration_ro, seconds_from_env
from app.main import create_app
from app.notify import FakeNotifier, build_inline_keyboard
from app.security import RuleHit
from app.tracker import FakeTracker
from app.video import FakeSource

NAMES = (
 "VIGILO_COOLDOWN_SECONDS",
 "VIGILO_SNOOZE_SECONDS",
 "VIGILO_ESCALATION_SECONDS",
 "VIGILO_CAMERA_OFFLINE_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
 for name in NAMES:
     monkeypatch.delenv(name, raising=False)


def _app(tmp_path: Path, clock: FakeClock):
 return create_app(
     source=FakeSource(),
     tracker=FakeTracker(),
     db_path=tmp_path / "vigilo.db",
     clock=clock,
     notifier=FakeNotifier(),
     snapshot_dir=tmp_path / "snaps",
     auto_start=False,
 )


def _hit() -> RuleHit:
 return RuleHit("z-door", "Intrare", "r1", "loiter", "high", 1)


def test_seconds_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
 name = NAMES[0]
 assert seconds_from_env(name, 300.0) == 300.0
 monkeypatch.setenv(name, " ")
 assert seconds_from_env(name, 300.0) == 300.0
 monkeypatch.setenv(name, "30")
 assert seconds_from_env(name, 300.0) == 30.0


@pytest.mark.parametrize("value", ["30s", "-1", "nan", "inf"])
def test_a_wrong_duration_stops_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
 monkeypatch.setenv("VIGILO_ESCALATION_SECONDS", value)
 with pytest.raises(ValueError, match="VIGILO_ESCALATION_SECONDS"):
     with TestClient(_app(tmp_path, FakeClock())):
         pass


@pytest.mark.parametrize(
 ("env", "cooldown", "snooze", "escalation", "offline"),
 [
     ({}, 300.0, 3600.0, 180.0, 30.0),
     (dict(zip(NAMES, ("30", "60", "20", "10"))), 30.0, 60.0, 20.0, 10.0),
 ],
)
def test_app_uses_the_durations(
 tmp_path: Path,
 monkeypatch: pytest.MonkeyPatch,
 env: dict[str, str],
 cooldown: float,
 snooze: float,
 escalation: float,
 offline: float,
) -> None:
 for name, value in env.items():
     monkeypatch.setenv(name, value)
 clock = FakeClock()
 app = _app(tmp_path, clock)

 with TestClient(app) as client:
     manager = app.state.pipeline.incidents

     def opened_after(seconds: float) -> bool:
         clock.advance(seconds)
         return manager.handle_hit(_hit(), clock.now()) is not None

     assert opened_after(0.0)
     clock.advance(escalation - 1.0)
     assert manager.check_escalations(clock.now()) == []
     clock.advance(1.0)
     assert len(manager.check_escalations(clock.now())) == 1

     client.post("/api/incidents/1/ack")
     assert not opened_after(cooldown - 1.0)
     assert opened_after(1.0)

     client.post("/api/incidents/2/snooze")
     assert not opened_after(snooze - 1.0)
     assert opened_after(1.0)

     client.put("/api/arming", json={"mode": "armed"})
     app.state.pipeline.step_once()
     clock.advance(offline - 1.0)
     app.state.pipeline.step_once()
     assert client.get("/api/incidents").json()[0]["rule_types"] == ["loiter"]
     clock.advance(1.0)
     app.state.pipeline.step_once()
     assert client.get("/api/incidents").json()[0]["rule_types"] == ["camera_offline"]

     with client.websocket_connect("/ws/events") as ws:
         assert ws.receive_json()["snooze_seconds"] == snooze


def test_snooze_button_shows_the_real_duration() -> None:
 assert [format_duration_ro(s) for s in (3600, 7200, 1800, 45, 90)] == ["1 oră", "2 h", "30 min", "45 s", "90 s"]
 assert build_inline_keyboard(7, 1800.0)["inline_keyboard"][0][2]["text"] == "Ignoră 30 min"
