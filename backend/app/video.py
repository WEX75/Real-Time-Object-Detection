"""Video sources (Strategy): RtspSource, FileSource, DeviceSource, and FakeSource."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Protocol

import cv2
import numpy as np

from .schemas import SourceConfig

logger = logging.getLogger(__name__)

CaptureFactory = Callable[[Any], Any]


class VideoSource(Protocol):
    kind: str
    uri: str

    def read(self) -> np.ndarray | None:
        """Read the next BGR frame, or None if temporarily unavailable / exhausted."""
        ...

    def close(self) -> None: ...


class _OpenCvSource:
    """Base wrapper around `cv2.VideoCapture` with injectable factory for testing."""

    def __init__(
        self,
        kind: str,
        uri: str,
        target: Any,
        capture_factory: CaptureFactory = cv2.VideoCapture,
    ) -> None:
        self.kind = kind
        self.uri = uri
        self._target = target
        self._factory = capture_factory
        self._cap = self._factory(self._target)

    def _reopen(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
        self._cap = self._factory(self._target)

    def close(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None


class RtspSource(_OpenCvSource):
    """RTSP stream reader with automatic reconnect when frames drop."""

    kind = "rtsp"

    def __init__(
        self,
        uri: str,
        capture_factory: CaptureFactory = cv2.VideoCapture,
        reconnect_delay: float = 0.5,
    ) -> None:
        super().__init__("rtsp", uri, uri, capture_factory=capture_factory)
        self._reconnect_delay = reconnect_delay

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            self._reopen()
        if self._cap is not None and self._cap.isOpened():
            ok, frame = self._cap.read()
            if ok and frame is not None:
                return frame

        logger.warning("RTSP stream %s disconnected; attempting reconnect", self.uri)
        if self._reconnect_delay > 0:
            time.sleep(self._reconnect_delay)
        self._reopen()
        if self._cap is not None and self._cap.isOpened():
            ok, frame = self._cap.read()
            if ok and frame is not None:
                return frame
        return None


class FileSource(_OpenCvSource):
    """Video file reader that loops back to the first frame at EOF."""

    kind = "file"

    def __init__(
        self,
        uri: str,
        capture_factory: CaptureFactory = cv2.VideoCapture,
    ) -> None:
        super().__init__("file", uri, uri, capture_factory=capture_factory)

    def read(self) -> np.ndarray | None:
        if self._cap is None or not self._cap.isOpened():
            return None
        ok, frame = self._cap.read()
        if ok and frame is not None:
            return frame

        # End of file: rewind to frame 0 and read once more.
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = self._cap.read()
        if ok and frame is not None:
            return frame
        return None


class DeviceSource(_OpenCvSource):
    """Local camera device reader (e.g. URI '0' -> device index 0)."""

    kind = "device"

    def __init__(
        self,
        uri: str = "0",
        capture_factory: CaptureFactory = cv2.VideoCapture,
    ) -> None:
        index = int(uri.strip()) if uri.strip() else 0
        super().__init__("device", uri, index, capture_factory=capture_factory)

    def read(self) -> np.ndarray | None:
        if self._cap is None or not self._cap.isOpened():
            return None
        ok, frame = self._cap.read()
        if ok and frame is not None:
            return frame
        return None


class FakeSource:
    """In-memory video source for tests without cameras or video files."""

    kind = "fake"

    def __init__(
        self,
        frames: Iterable[np.ndarray] = (),
        *,
        uri: str = "fake://camera",
        loop: bool = True,
    ) -> None:
        self.uri = uri
        self._frames: list[np.ndarray] = [f.copy() for f in frames]
        self._loop = loop
        self._index = 0
        self.closed = False

    def push(self, *frames: np.ndarray) -> None:
        self._frames.extend(f.copy() for f in frames)

    def read(self) -> np.ndarray | None:
        if self.closed or not self._frames:
            return None
        if self._index >= len(self._frames):
            if not self._loop:
                return None
            self._index = 0
        frame = self._frames[self._index].copy()
        self._index += 1
        return frame

    def close(self) -> None:
        self.closed = True


def create_video_source(
    config: SourceConfig,
    capture_factory: CaptureFactory = cv2.VideoCapture,
) -> VideoSource:
    """Instantiate the concrete VideoSource matching `config.kind`."""
    if config.kind == "rtsp":
        return RtspSource(config.uri, capture_factory=capture_factory)
    if config.kind == "file":
        return FileSource(config.uri, capture_factory=capture_factory)
    if config.kind == "device":
        return DeviceSource(config.uri, capture_factory=capture_factory)
    raise ValueError(f"unsupported video source kind: {config.kind!r}")