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

 clock.advance(299.0)
 assert mgr.handle_hit(make_hit(), clock.now()) is None

 clock.advance(2.0)
 inc2 = mgr.handle_hit(make_hit(), clock.now())
 assert inc2 is not None
 assert inc2.id != inc1.id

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

 assert not snap_dir.exists()

 inc = mgr.handle_hit(make_hit(), clock.now(), frame=b"\xff\xd8\xff\xe0fake-jpeg")
 assert inc is not None
 assert inc.snapshot_url == f"/api/incidents/{inc.id}/snapshot"
 assert len(list(snap_dir.glob("*.jpg"))) == 1

 clock.advance(6 * 86400.0)
 assert store.cleanup(clock.now()) == []
 assert len(list(snap_dir.glob("*.jpg"))) == 1

 clock.advance(86400.0)
 deleted = store.cleanup(clock.now())
 assert len(deleted) == 1
 assert list(snap_dir.glob("*.jpg")) == []
 db.close()


def test_cooldown_blocks_only_the_acknowledged_rule_types(tmp_path: Path) -> None:
 clock = FakeClock()
 db = Database(tmp_path / "vigilo.db")
 bus = InProcessEventBus()
 events: list[str] = []
 bus.subscribe(INCIDENTS_TOPIC, lambda message: events.append(message["type"]))
 mgr = IncidentManager(IncidentRepository(db), bus=bus, cooldown_seconds=300.0)

 loiter = mgr.handle_hit(make_hit(rule_type="loiter"), clock.now())
 assert loiter is not None
 mgr.acknowledge(loiter.id, clock.now())

 clock.advance(10.0)
 assert mgr.handle_hit(make_hit(rule_type="loiter"), clock.now()) is None

 group = mgr.handle_hit(make_hit(rule_type="group", severity="low", people_count=3), clock.now())
 assert group is not None
 assert group.id != loiter.id
 assert group.rule_types == ["group"]

 # Loiter is still in cooldown, so it must not change the new incident either.
 assert mgr.handle_hit(make_hit(rule_type="loiter", severity="high"), clock.now()) is None
 assert events == ["incident_opened", "incident_updated", "incident_opened"]

 clock.advance(290.0)
 merged = mgr.handle_hit(make_hit(rule_type="loiter", severity="high"), clock.now())
 assert merged is not None
 assert merged.id == group.id
 assert merged.rule_types == ["group", "loiter"]
 db.close()


def test_cooldown_covers_every_rule_type_of_the_acknowledged_incident(tmp_path: Path) -> None:
 clock = FakeClock()
 db = Database(tmp_path / "vigilo.db")
 mgr = IncidentManager(IncidentRepository(db), cooldown_seconds=300.0)

 incident = mgr.handle_hit(make_hit(rule_type="loiter"), clock.now())
 assert incident is not None
 mgr.handle_hit(make_hit(rule_type="group"), clock.now())
 mgr.acknowledge(incident.id, clock.now())

 clock.advance(10.0)
 assert mgr.handle_hit(make_hit(rule_type="loiter"), clock.now()) is None
 assert mgr.handle_hit(make_hit(rule_type="group"), clock.now()) is None
 other_zone = mgr.handle_hit(make_hit(zone_id="z-in", zone_name="Interior", rule_type="loiter"), clock.now())
 assert other_zone is not None
 db.close()


def test_snooze_still_silences_every_rule_type_of_the_zone(tmp_path: Path) -> None:
 clock = FakeClock()
 db = Database(tmp_path / "vigilo.db")
 mgr = IncidentManager(IncidentRepository(db), snooze_seconds=3600.0)

 incident = mgr.handle_hit(make_hit(rule_type="loiter"), clock.now())
 assert incident is not None
 mgr.snooze(incident.id, clock.now())

 clock.advance(10.0)
 assert mgr.handle_hit(make_hit(rule_type="group"), clock.now()) is None
 db.close()
