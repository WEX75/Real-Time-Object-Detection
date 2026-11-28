"""Incident lifecycle: aggregation, cooldown, snooze, escalation, and snapshots."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from .database import IncidentRepository
from .events import EventBus
from .schemas import Incident, IncidentStatus, Severity
from .security import RuleHit
from .snapshots import SnapshotStore

INCIDENTS_TOPIC = "vigilo/incidents"

DEFAULT_COOLDOWN_SECONDS = 300.0
DEFAULT_SNOOZE_SECONDS = 3600.0
DEFAULT_ESCALATION_SECONDS = 180.0

_ACTIVE_STATUSES: set[IncidentStatus] = {"open", "escalated"}


class IncidentManager:
    """Coordinates incident creation, aggregation, cooldowns, snoozing, and escalation."""

    def __init__(
        self,
        repo: IncidentRepository,
        bus: EventBus | None = None,
        snapshots: SnapshotStore | None = None,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        snooze_seconds: float = DEFAULT_SNOOZE_SECONDS,
        escalation_seconds: float = DEFAULT_ESCALATION_SECONDS,
    ) -> None:
        self._repo = repo
        self._bus = bus
        self._snapshots = snapshots
        self._cooldown_seconds = cooldown_seconds
        self._snooze_seconds = snooze_seconds
        self._escalation_seconds = escalation_seconds

        self._lock = threading.Lock()
        self._active_by_zone: dict[str | None, int] = {}
        self._opened_ts: dict[int, float] = {}
        self._cooldown_until: dict[str | None, float] = {}
        self._snoozed_until: dict[str | None, float] = {}

        for existing in reversed(self._repo.recent(limit=200)):
            if existing.status in _ACTIVE_STATUSES:
                self._active_by_zone[existing.zone_id] = existing.id
                self._opened_ts[existing.id] = existing.opened_at.timestamp()

    def _publish(self, event_type: str, incident: Incident) -> None:
        if self._bus is not None:
            self._bus.publish(INCIDENTS_TOPIC, {"type": event_type, "incident": incident})

    def handle_hit(self, hit: RuleHit, now: float, frame: Any = None) -> Incident | None:
        """Process a triggered rule hit: aggregate into an open incident or open a new one."""
        to_publish: tuple[str, Incident] | None = None

        with self._lock:
            if now < self._snoozed_until.get(hit.zone_id, 0.0):
                return None

            active_id = self._active_by_zone.get(hit.zone_id)
            if active_id is not None:
                current = self._repo.get(active_id)
                if current is not None and current.status in _ACTIVE_STATUSES:
                    merged_rules = list(dict.fromkeys([*current.rule_types, hit.rule_type]))
                    new_severity: Severity = (
                        "high" if (current.severity == "high" or hit.severity == "high") else "low"
                    )
                    new_people = max(current.people_count, hit.people_count)
                    updated = self._repo.update(
                        current.id,
                        rule_types=merged_rules,
                        severity=new_severity,
                        people_count=new_people,
                    )
                    assert updated is not None
                    to_publish = ("incident_updated", updated)
                else:
                    self._active_by_zone.pop(hit.zone_id, None)

            if to_publish is None:
                if now < self._cooldown_until.get(hit.zone_id, 0.0):
                    return None

                opened_at = datetime.fromtimestamp(now, tz=timezone.utc)
                incident = self._repo.create(
                    opened_at=opened_at,
                    zone_id=hit.zone_id,
                    zone_name=hit.zone_name,
                    rule_types=[hit.rule_type],
                    severity=hit.severity,
                    status="open",
                    people_count=hit.people_count,
                )
                if self._snapshots is not None and frame is not None:
                    snap_path = self._snapshots.save(incident.id, frame, now)
                    with_snap = self._repo.set_snapshot_path(incident.id, snap_path)
                    if with_snap is not None:
                        incident = with_snap

                self._active_by_zone[hit.zone_id] = incident.id
                self._opened_ts[incident.id] = now
                to_publish = ("incident_opened", incident)

        event_type, result = to_publish
        self._publish(event_type, result)
        return result

    def _transition_closed(
        self,
        incident_id: int,
        new_status: IncidentStatus,
        now: float,
        *,
        snooze: bool = False,
    ) -> Incident | None:
        with self._lock:
            current = self._repo.get(incident_id)
            if current is None:
                return None

            updated = self._repo.update(incident_id, status=new_status)
            assert updated is not None

            if self._active_by_zone.get(current.zone_id) == incident_id:
                self._active_by_zone.pop(current.zone_id, None)
            self._opened_ts.pop(incident_id, None)

            if snooze:
                self._snoozed_until[current.zone_id] = now + self._snooze_seconds
            else:
                self._cooldown_until[current.zone_id] = now + self._cooldown_seconds

        self._publish("incident_updated", updated)
        return updated

    def acknowledge(self, incident_id: int, now: float) -> Incident | None:
        return self._transition_closed(incident_id, "acknowledged", now)

    def mark_false_alarm(self, incident_id: int, now: float) -> Incident | None:
        return self._transition_closed(incident_id, "false_alarm", now)

    def snooze(self, incident_id: int, now: float) -> Incident | None:
        return self._transition_closed(incident_id, "closed", now, snooze=True)

    def close(self, incident_id: int, now: float) -> Incident | None:
        return self._transition_closed(incident_id, "closed", now)

    def check_escalations(self, now: float) -> list[Incident]:
        """Escalate unacknowledged open incidents that exceeded `escalation_seconds`."""
        escalated: list[Incident] = []
        with self._lock:
            for incident_id, opened_at in list(self._opened_ts.items()):
                if now - opened_at < self._escalation_seconds:
                    continue
                current = self._repo.get(incident_id)
                if current is None or current.status != "open":
                    continue
                updated = self._repo.update(incident_id, status="escalated")
                if updated is not None:
                    escalated.append(updated)

        for incident in escalated:
            self._publish("incident_escalated", incident)
        return escalated