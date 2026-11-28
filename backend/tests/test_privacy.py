from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.clock import FakeClock
from app.main import create_app
from app.notify import FakeNotifier
from app.schemas import Track
from app.tracker import FakeTracker
from app.video import FakeSource


def test_privacy_no_images_without_incidents_and_retention_cleanup(tmp_path: Path) -> None:
    clock = FakeClock()
    db_file = tmp_path / "vigilo.db"
    snap_dir = tmp_path / "snapshots"
    person = Track(label="person", confidence=0.9, box=(0.35, 0.25, 0.45, 0.65), track_id=1)

    app = create_app(
        source=FakeSource([np.zeros((480, 640, 3), dtype=np.uint8)]),
        tracker=FakeTracker([[], [], [person], [person]]),
        db_path=db_file,
        clock=clock,
        notifier=FakeNotifier(),
        snapshot_dir=snap_dir,
        retention_days=7.0,
        auto_start=False,
    )

    with TestClient(app) as client:
        client.put("/api/arming", json={"mode": "armed", "schedule": {"start": "22:00", "end": "07:00"}})
        zone = client.post(
            "/api/zones",
            json={"name": "Interior", "kind": "normal", "rect": [0.2, 0.2, 0.5, 0.6]},
        ).json()
        client.post(
            "/api/rules",
            json={"zone_id": zone["id"], "type": "intrusion", "seconds": 2.0, "severity": "high"},
        )

        # 1. Frames without incidents -> only SQLite DB exists on disk, zero JPEGs.
        app.state.pipeline.step_once()
        clock.advance(1.0)
        app.state.pipeline.step_once()

        assert db_file.exists()
        assert not snap_dir.exists()
        assert list(tmp_path.rglob("*.jpg")) == []

        # 2. Incident occurs -> exactly one JPEG snapshot is written.
        clock.advance(1.0)
        app.state.pipeline.step_once()
        clock.advance(2.0)
        app.state.pipeline.step_once()

        jpegs = list(snap_dir.glob("*.jpg"))
        assert len(jpegs) == 1

        # 3. Retention expires (7 days) -> snapshot is automatically deleted.
        clock.advance(7 * 86400.0 + 1.0)
        app.state.pipeline.step_once()
        assert list(snap_dir.glob("*.jpg")) == []