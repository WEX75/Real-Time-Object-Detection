from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.database import (
    Database,
    IncidentRepository,
    RuleRepository,
    SettingsRepository,
    UnknownZoneError,
    ZoneRepository,
)
from app.schemas import ArmingConfig, ArmingSchedule, RuleIn, SourceConfig, ZoneIn


def test_zone_and_rule_crud_with_cascade_delete(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    zones = ZoneRepository(db)
    rules = RuleRepository(db)

    zone = zones.add(ZoneIn(name="Intrare", kind="forbidden", rect=(0.1, 0.2, 0.3, 0.4)))
    assert len(zones.list_all()) == 1
    assert zones.get(zone.id) == zone

    rule = rules.add(RuleIn(zone_id=zone.id, type="loiter", seconds=15.0, severity="high"))
    assert len(rules.list_all()) == 1

    patched = rules.update(rule.id, {"seconds": 30.0, "enabled": False})
    assert patched is not None
    assert patched.seconds == 30.0
    assert patched.enabled is False

    assert zones.delete(zone.id) is True
    assert zones.list_all() == []
    assert rules.list_all() == []
    db.close()


def test_rule_validation_and_unknown_zone(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    zones = ZoneRepository(db)
    rules = RuleRepository(db)

    with pytest.raises(UnknownZoneError):
        rules.add(RuleIn(zone_id="z-missing", type="intrusion", seconds=2.0))

    zone = zones.add(ZoneIn(name="Interior", kind="normal", rect=(0.2, 0.2, 0.5, 0.5)))
    rule = rules.add(RuleIn(zone_id=zone.id, type="intrusion", seconds=2.0))

    with pytest.raises(ValidationError):
        rules.update(rule.id, {"type": "group"})

    db.close()


def test_settings_and_incident_repositories(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    settings = SettingsRepository(db)
    incidents = IncidentRepository(db)

    assert settings.get_arming().mode == "schedule"
    cfg = ArmingConfig(mode="armed", schedule=ArmingSchedule(start="23:00", end="06:00"))
    settings.set_arming(cfg)
    assert settings.get_arming() == cfg

    assert settings.get_source() is None
    src = SourceConfig(kind="file", uri="demo.mp4")
    settings.set_source(src)
    assert settings.get_source() == src

    t1 = datetime(2026, 11, 28, 1, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 28, 2, 0, tzinfo=timezone.utc)
    inc1 = incidents.create(
        opened_at=t1,
        zone_id="z1",
        zone_name="Intrare",
        rule_types=["loiter"],
        severity="low",
        status="open",
        people_count=1,
    )
    assert inc1.snapshot_url is None

    inc2 = incidents.create(
        opened_at=t2,
        zone_id="z2",
        zone_name="Interior",
        rule_types=["intrusion"],
        severity="high",
        status="open",
        people_count=2,
        snapshot_path=str(tmp_path / "incident_2.jpg"),
    )
    assert inc2.snapshot_url == f"/api/incidents/{inc2.id}/snapshot"
    assert [i.id for i in incidents.recent(limit=10)] == [inc2.id, inc1.id]

    db.close()