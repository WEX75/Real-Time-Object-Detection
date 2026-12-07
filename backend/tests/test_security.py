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

 clock.advance(0.6)
 assert engine.update([], clock.now(), armed=True) == []

 clock.advance(0.5)
 hits = engine.update([person_in(INSIDE_ZONE, 1)], clock.now(), armed=True)
 assert len(hits) == 1
 assert hits[0].rule_type == "intrusion"
 assert hits[0].zone_id == INSIDE_ZONE.id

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

 for _ in range(15):
     assert engine.update([person_in(DOOR_ZONE, 1), person_in(DOOR_ZONE, 2)], clock.now(), armed=True) == []
     clock.advance(1.0)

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

 assert engine.update([], clock.now(), armed=True) == []
 clock.advance(1.0)
 assert engine.update([person_in(DOOR_ZONE, 10)], clock.now(), armed=True) == []
 clock.advance(2.0)
 assert engine.update([], clock.now(), armed=True) == []
 clock.advance(1.5)

 clock.advance(30.0)
 assert engine.update([person_in(DOOR_ZONE, 11)], clock.now(), armed=True) == []
 clock.advance(2.0)
 assert engine.update([], clock.now(), armed=True) == []
 clock.advance(1.5)

 clock.advance(40.0)
 hits = engine.update([person_in(DOOR_ZONE, 12)], clock.now(), armed=True)
 assert len(hits) == 1
 assert hits[0].rule_type == "repeated_entries"
 assert hits[0].detail["entries"] == 3


def _entries_engine(entries: int) -> SecurityEngine:
 rule = Rule(id="r-rep", zone_id=DOOR_ZONE.id, type="repeated_entries", entries=entries, window_seconds=600.0)
 return SecurityEngine([DOOR_ZONE], [rule])


def _run(
 engine: SecurityEngine,
 clock: FakeClock,
 track_ids: list[int | None],
 *,
 seconds: float = 2.0,
 armed: bool = True,
) -> list[int]:
 """Keep `track_ids` in the door zone for a while; returns the entry count of every hit."""
 hits = []
 for _ in range(int(seconds / 0.1)):
     tracks = [person_in(DOOR_ZONE, tid) for tid in track_ids]
     hits += [h.detail["entries"] for h in engine.update(tracks, clock.now(), armed=armed)]
     clock.advance(0.1)
 return hits


def test_repeated_entries_ignores_people_already_inside_when_armed() -> None:
 clock = FakeClock()
 engine = _entries_engine(entries=2)

 assert _run(engine, clock, [1, 2, 3], armed=False) == []
 assert _run(engine, clock, [1, 2, 3]) == []

 assert _run(engine, clock, [1, 2, 3, 4]) == []
 assert _run(engine, clock, [1, 2, 3, 4, 5]) == [2]


def test_repeated_entries_ignores_people_inside_when_started_already_armed() -> None:
 clock = FakeClock()
 engine = _entries_engine(entries=2)

 assert _run(engine, clock, [1, 2, 3]) == []


def test_repeated_entries_remembers_a_person_missed_in_the_frame_of_arming() -> None:
 clock = FakeClock()
 engine = _entries_engine(entries=2)

 _run(engine, clock, [1, 2], armed=False)
 _run(engine, clock, [], seconds=0.3)
 assert _run(engine, clock, [1, 2]) == []


def test_repeated_entries_forgets_entries_made_before_arming() -> None:
 clock = FakeClock()
 engine = _entries_engine(entries=2)

 for armed in (True, False):
     _run(engine, clock, [], armed=armed)
     assert _run(engine, clock, [1], armed=armed) == []
 _run(engine, clock, [], armed=False)
 assert _run(engine, clock, [1]) == []
 _run(engine, clock, [])
 assert _run(engine, clock, [1]) == [2]


def test_repeated_entries_counts_one_entry_while_the_tracker_assigns_an_id() -> None:
 """ByteTrack reports a newcomer without an ID for a frame, and may change the ID of someone inside."""
 clock = FakeClock()
 engine = _entries_engine(entries=2)

 _run(engine, clock, [])
 assert _run(engine, clock, [None], seconds=0.1) == []
 assert _run(engine, clock, [7]) == []
 assert _run(engine, clock, [8]) == []

 _run(engine, clock, [])
 assert _run(engine, clock, [None], seconds=0.1) == [2]
 assert _run(engine, clock, [9]) == []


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

 clock.advance(10.0)
 assert engine.check_camera_offline(clock.now(), armed=True) is None
