"""Arming schedule and manual override on the Europe/Bucharest timezone."""

from __future__ import annotations

import threading
from datetime import datetime, time
from zoneinfo import ZoneInfo

from .schemas import ArmingConfig, ArmingState

DEFAULT_TIMEZONE = "Europe/Bucharest"


def parse_hhmm(value: str) -> time:
    """Parse a 24-hour 'HH:MM' string into a naive `datetime.time`."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"invalid time format {value!r}; expected HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    return time(hour=hour, minute=minute)


class ArmingController:
    """Evaluates whether the security system is armed at a given timestamp."""

    def __init__(self, config: ArmingConfig | None = None, tz_name: str = DEFAULT_TIMEZONE) -> None:
        self._lock = threading.Lock()
        self._tz = ZoneInfo(tz_name)
        self._config = ArmingConfig()
        if config is not None:
            self.configure(config)
        else:
            parse_hhmm(self._config.schedule.start)
            parse_hhmm(self._config.schedule.end)

    def configure(self, config: ArmingConfig) -> ArmingConfig:
        parse_hhmm(config.schedule.start)
        parse_hhmm(config.schedule.end)
        with self._lock:
            self._config = config.model_copy(deep=True)
            return self._config.model_copy(deep=True)

    def get_config(self) -> ArmingConfig:
        with self._lock:
            return self._config.model_copy(deep=True)

    def is_armed(self, now: float) -> bool:
        with self._lock:
            mode = self._config.mode
            start_str = self._config.schedule.start
            end_str = self._config.schedule.end

        if mode == "armed":
            return True
        if mode == "disarmed":
            return False

        start = parse_hhmm(start_str)
        end = parse_hhmm(end_str)
        local_time = datetime.fromtimestamp(now, tz=self._tz).time()

        if start < end:
            return start <= local_time < end
        if start > end:
            return local_time >= start or local_time < end
        return False

    def state(self, now: float) -> ArmingState:
        cfg = self.get_config()
        return ArmingState(
            mode=cfg.mode,
            schedule=cfg.schedule,
            armed_now=self.is_armed(now),
        )