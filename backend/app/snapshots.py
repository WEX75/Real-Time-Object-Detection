"""Incident snapshot storage and retention cleanup."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

DEFAULT_SNAPSHOT_DIR = "snapshots"
DEFAULT_RETENTION_DAYS = 7.0


class SnapshotStore:
    """Writes JPEG snapshots only when incidents occur and removes expired files."""

    def __init__(
        self,
        directory: str | Path | None = None,
        retention_days: float | None = None,
    ) -> None:
        raw_dir = directory if directory is not None else os.environ.get("SNAPSHOT_DIR", DEFAULT_SNAPSHOT_DIR)
        raw_days = (
            retention_days
            if retention_days is not None
            else float(os.environ.get("SNAPSHOT_RETENTION_DAYS", DEFAULT_RETENTION_DAYS))
        )
        self.directory = Path(raw_dir)
        self.retention_days = float(raw_days)

    def save(self, incident_id: int, frame: Any, now: float) -> str:
        """Persist a single JPEG snapshot for an incident and stamp its mtime."""
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"incident_{incident_id}.jpg"

        if isinstance(frame, (bytes, bytearray, memoryview)):
            data = bytes(frame)
        else:
            import cv2

            ok, encoded = cv2.imencode(".jpg", frame)
            if not ok:
                raise ValueError("failed to encode snapshot frame as JPEG")
            data = encoded.tobytes()

        path.write_bytes(data)
        os.utime(path, (now, now))
        return str(path)

    def read(self, snapshot_path: str | Path) -> bytes | None:
        """Return JPEG bytes for an existing snapshot path, or None if missing."""
        path = Path(snapshot_path)
        if not path.is_file():
            return None
        return path.read_bytes()

    def cleanup(self, now: float) -> list[Path]:
        """Delete snapshots older than `retention_days` relative to `now`."""
        if not self.directory.exists():
            return []

        max_age = self.retention_days * 86400.0
        deleted: list[Path] = []
        for path in sorted(self.directory.glob("*.jpg")):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if now - mtime >= max_age:
                path.unlink(missing_ok=True)
                deleted.append(path)
        return deleted