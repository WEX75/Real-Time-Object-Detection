from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.schedule import ArmingController
from app.schemas import ArmingConfig, ArmingSchedule

BUCHAREST = ZoneInfo("Europe/Bucharest")


def ts(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> float:
    return datetime(year, month, day, hour, minute, second, tzinfo=BUCHAREST).timestamp()


def test_overnight_schedule_boundaries() -> None:
    ctrl = ArmingController(ArmingConfig(mode="schedule", schedule=ArmingSchedule(start="22:00", end="07:00")))
    assert not ctrl.is_armed(ts(2026, 11, 28, 21, 59, 59))
    assert ctrl.is_armed(ts(2026, 11, 28, 22, 0, 0))
    assert ctrl.is_armed(ts(2026, 11, 29, 2, 30, 0))
    assert ctrl.is_armed(ts(2026, 11, 29, 6, 59, 59))
    assert not ctrl.is_armed(ts(2026, 11, 29, 7, 0, 0))


def test_same_day_schedule() -> None:
    ctrl = ArmingController(ArmingConfig(mode="schedule", schedule=ArmingSchedule(start="09:00", end="17:00")))
    assert not ctrl.is_armed(ts(2026, 11, 28, 8, 59))
    assert ctrl.is_armed(ts(2026, 11, 28, 9, 0))
    assert ctrl.is_armed(ts(2026, 11, 28, 16, 59))
    assert not ctrl.is_armed(ts(2026, 11, 28, 17, 0))


def test_manual_overrides_ignore_schedule() -> None:
    ctrl = ArmingController(ArmingConfig(mode="armed", schedule=ArmingSchedule(start="22:00", end="07:00")))
    assert ctrl.is_armed(ts(2026, 11, 28, 14, 0))
    assert ctrl.state(ts(2026, 11, 28, 14, 0)).armed_now is True

    ctrl.configure(ArmingConfig(mode="disarmed", schedule=ArmingSchedule(start="22:00", end="07:00")))
    assert not ctrl.is_armed(ts(2026, 11, 28, 23, 30))
    assert ctrl.state(ts(2026, 11, 28, 23, 30)).armed_now is False


def test_invalid_schedule_time_rejected() -> None:
    with pytest.raises(ValueError):
        ArmingController(ArmingConfig(mode="schedule", schedule=ArmingSchedule(start="25:00", end="07:00")))