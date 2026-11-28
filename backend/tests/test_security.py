from app.clock import FakeClock
from app.schemas import Rule, Track, Zone
from app.security import SecurityEngine

DOOR_ZONE = Zone(id="z-door", name="Intrare", kind="forbidden", rect=(0.2, 0.2, 0.4, 0.4))
INSIDE_ZONE = Zone(id="z-in", name="Interior", kind="normal", rect=(0.6, 0.2, 0.3, 0.5))


def person_in(zone: Zone, track_id: int | None = 1) -> Track:
    assert zone.rect is not None
    x, y, w, h = zone.rect
    cx = x + w / 2
    cy = y + h / 2
    return Track(label="person", confidence=0.9, box=(cx - 0.02, cy - 0.1, cx + 0.02, cy), track_id=track_id)


def test_disarmed_emits_nothing() -> None:
    clock = FakeClock()
    rule = Rule(id="r1", zone_id=INSIDE_ZONE.id, type="intrusion", seconds=2.0)
    engine = SecurityEngine([INSIDE_ZONE], [rule])

    for _ in range(10):
        assert engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=False) == []
        clock.advance(1.0)
    assert engine.check_camera_offline(clock.now(), armed=False) is None


def test_intrusion_with_debounce() -> None:
    clock = FakeClock()
    rule = Rule(id="r-int", zone_id=INSIDE_ZONE.id, type="intrusion", seconds=2.0)
    engine = SecurityEngine([INSIDE_ZONE], [rule])

    assert engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=True) == []
    clock.advance(1.0)
    assert engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=True) == []

    # Missed by detector for 0.6s (< 1.0s debounce): timer must not reset.
    clock.advance(0.6)
    assert engine.update([], clock.now(), armed=True) == []

    clock.advance(0.5)
    hits = engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=True)
    assert len(hits) == 1
    assert hits[0].rule_type == "intrusion"
    assert hits[0].zone_id == INSIDE_ZONE.id

    # Stays inside: does not emit duplicate hits every frame.
    clock.advance(1.0)
    assert engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=True) == []


def test_loiter_tracks_same_id_in_forbidden_zone() -> None:
    clock = FakeClock()
    rule = Rule(id="r-loiter", zone_id=DOOR_ZONE.id, type="loiter", seconds=15.0)
    engine = SecurityEngine([DOOR_ZONE], [rule])

    engine.update([person_in(DOOR_ZONE, 42)], clock.now(), armed=True)
    clock.advance(10.0)
    assert engine.update([person_in(DOOR_ZONE, 42)], clock.now(), armed=True) == []

    clock.advance(5.0)
    hits = engine.update([person_in(DOOR_ZONE, 42)], clock.now(), armed=True)
    assert len(hits) == 1
    assert hits[0].rule_type == "loiter"
    assert hits[0].detail["track_id"] == 42


def test_group_requires_min_people_for_duration() -> None:
    clock = FakeClock()
    rule = Rule(id="r-grp", zone_id=DOOR_ZONE.id, type="group", min_people=3, seconds=10.0)
    engine = SecurityEngine([DOOR_ZONE], [rule])

    # Only 2 people: never fires.
    for _ in range(15):
        assert engine.update([person_in(DOOR_ZONE, 1), person_in(DOOR_ZONE, 2)], clock.now(), armed=True) == []
        clock.advance(1.0)

    # 3 people arrive and stay 10s.
    trio = [person_in(DOOR_ZONE, 1), person_in(DOOR_ZONE, 2), person_in(DOOR_ZONE, 3)]
    assert engine.update(trio, clock.now(), armed=True) == []
    clock.advance(10.0)
    hits = engine.update(trio, clock.now(), armed=True)
    assert len(hits) == 1
    assert hits[0].rule_type == "group"
    assert hits[0].people_count == 3


def test_repeated_entries_counts_entries_across_different_track_ids() -> None:
    clock = FakeClock()
    rule = Rule(id="r-rep", zone_id=DOOR_ZONE.id, type="repeated_entries", entries=3, window_seconds=600.0)
    engine = SecurityEngine([DOOR_ZONE], [rule])

    # Entry 1 (track 10)
    assert engine.update([person_in(DOOR_ZONE, 10)], clock.now(), armed=True) == []
    clock.advance(2.0)
    assert engine.update([], clock.now(), armed=True) == []
    clock.advance(1.5)  # > 1.0s debounce: track 10 exited

    # Entry 2 (new track 11 after re-entering frame)
    clock.advance(30.0)
    assert engine.update([person_in(DOOR_ZONE, 11)], clock.now(), armed=True) == []
    clock.advance(2.0)
    assert engine.update([], clock.now(), armed=True) == []
    clock.advance(1.5)

    # Entry 3 (new track 12 within 600s window) -> triggers!
    clock.advance(40.0)
    hits = engine.update([person_in(DOOR_ZONE, 12)], clock.now(), armed=True)
    assert len(hits) == 1
    assert hits[0].rule_type == "repeated_entries"
    assert hits[0].detail["entries"] == 3


def test_camera_offline_after_timeout_when_armed() -> None:
    clock = FakeClock()
    engine = SecurityEngine([DOOR_ZONE], [], offline_seconds=30.0)

    engine.update([], clock.now(), armed=True)
    clock.advance(29.0)
    assert engine.check_camera_offline(clock.now(), armed=True) is None

    clock.advance(1.0)
    hit = engine.check_camera_offline(clock.now(), armed=True)
    assert hit is not None
    assert hit.rule_type == "camera_offline"
    assert hit.zone_id is None
    assert hit.severity == "high"

    # Does not spam duplicate camera_offline hits until a new frame arrives.
    clock.advance(10.0)
    assert engine.check_camera_offline(clock.now(), armed=True) is None