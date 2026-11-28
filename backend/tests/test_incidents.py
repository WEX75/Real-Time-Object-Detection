from pathlib import Path

from app.clock import FakeClock
from app.database import Database, IncidentRepository
from app.events import InProcessEventBus
from app.incidents import INCIDENTS_TOPIC, IncidentManager
from app.security import RuleHit
from app.snapshots import SnapshotStore


def make_hit(
    zone_id: str | None = "z-door",
    zone_name: str | None = "Intrare",
    rule_type: str = "loiter",
    severity: str = "low",
    people_count: int = 1,
) -> RuleHit:
    return RuleHit(
        zone_id=zone_id,
        zone_name=zone_name,
        rule_id="r-1",
        rule_type=rule_type,
        severity=severity,  # type: ignore[arg-type]
        people_count=people_count,
    )


def test_aggregation_upgrades_severity_and_avoids_duplicate_incidents(tmp_path: Path) -> None:
    clock = FakeClock()
    db = Database(tmp_path / "vigilo.db")
    bus = InProcessEventBus()
    published: list[dict] = []
    bus.subscribe(INCIDENTS_TOPIC, published.append)

    mgr = IncidentManager(IncidentRepository(db), bus=bus)

    first = mgr.handle_hit(make_hit(rule_type="loiter", severity="low", people_count=1), clock.now())
    assert first is not None
    assert first.rule_types == ["loiter"]
    assert first.severity == "low"
    assert first.status == "open"

    clock.advance(5.0)
    second = mgr.handle_hit(make_hit(rule_type="group", severity="high", people_count=3), clock.now())
    assert second is not None
    assert second.id == first.id
    assert second.rule_types == ["loiter", "group"]
    assert second.severity == "high"
    assert second.people_count == 3
    assert [e["type"] for e in published] == ["incident_opened", "incident_updated"]
    db.close()


def test_cooldown_and_snooze_suppress_new_incidents(tmp_path: Path) -> None:
    clock = FakeClock()
    db = Database(tmp_path / "vigilo.db")
    mgr = IncidentManager(IncidentRepository(db), cooldown_seconds=300.0, snooze_seconds=3600.0)

    inc1 = mgr.handle_hit(make_hit(), clock.now())
    assert inc1 is not None

    acked = mgr.acknowledge(inc1.id, clock.now())
    assert acked is not None
    assert acked.status == "acknowledged"

    # Inside 300s cooldown: suppressed.
    clock.advance(299.0)
    assert mgr.handle_hit(make_hit(), clock.now()) is None

    # After cooldown expires: opens a new incident.
    clock.advance(2.0)
    inc2 = mgr.handle_hit(make_hit(), clock.now())
    assert inc2 is not None
    assert inc2.id != inc1.id

    # Snooze suppresses for 3600s.
    snoozed = mgr.snooze(inc2.id, clock.now())
    assert snoozed is not None
    assert snoozed.status == "closed"

    clock.advance(1800.0)
    assert mgr.handle_hit(make_hit(), clock.now()) is None

    clock.advance(1801.0)
    inc3 = mgr.handle_hit(make_hit(), clock.now())
    assert inc3 is not None
    assert inc3.id != inc2.id
    db.close()


def test_escalation_for_unacknowledged_open_incident(tmp_path: Path) -> None:
    clock = FakeClock()
    db = Database(tmp_path / "vigilo.db")
    bus = InProcessEventBus()
    events: list[dict] = []
    bus.subscribe(INCIDENTS_TOPIC, events.append)

    mgr = IncidentManager(IncidentRepository(db), bus=bus, escalation_seconds=180.0)
    inc = mgr.handle_hit(make_hit(severity="high"), clock.now())
    assert inc is not None

    clock.advance(179.0)
    assert mgr.check_escalations(clock.now()) == []

    clock.advance(1.0)
    escalated = mgr.check_escalations(clock.now())
    assert len(escalated) == 1
    assert escalated[0].id == inc.id
    assert escalated[0].status == "escalated"

    # Calling check_escalations again does not re-escalate.
    clock.advance(60.0)
    assert mgr.check_escalations(clock.now()) == []
    assert [e["type"] for e in events] == ["incident_opened", "incident_escalated"]
    db.close()


def test_snapshot_saved_only_on_incident_and_purged_after_retention(tmp_path: Path) -> None:
    clock = FakeClock()
    db = Database(tmp_path / "vigilo.db")
    snap_dir = tmp_path / "snaps"
    store = SnapshotStore(directory=snap_dir, retention_days=7.0)
    mgr = IncidentManager(IncidentRepository(db), snapshots=store)

    # Before any incident, snapshot directory is not even created.
    assert not snap_dir.exists()

    inc = mgr.handle_hit(make_hit(), clock.now(), frame=b"\xff\xd8\xff\xe0fake-jpeg")
    assert inc is not None
    assert inc.snapshot_url == f"/api/incidents/{inc.id}/snapshot"
    files = list(snap_dir.glob("*.jpg"))
    assert len(files) == 1

    # Before 7 days: retained.
    clock.advance(6 * 86400.0)
    assert store.cleanup(clock.now()) == []
    assert len(list(snap_dir.glob("*.jpg"))) == 1

    # At 7 days: deleted.
    clock.advance(86400.0)
    deleted = store.cleanup(clock.now())
    assert len(deleted) == 1
    assert list(snap_dir.glob("*.jpg")) == []
    db.close()