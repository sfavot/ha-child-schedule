"""Tests for the map position of the schedule tracker."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from custom_components.child_schedule.engine import ScheduleEngine
from custom_components.child_schedule.models import Child
from custom_components.child_schedule.rules import (
    DefaultRule,
    ExceptionRule,
    ManualOverride,
    ManualOverrideRule,
    ScheduleException,
)
from custom_components.child_schedule.utils.tracker_position import (
    position_from_metadata,
)

TZ = ZoneInfo("Europe/Paris")
CHILD = Child(id="alex", name="Alex", default_location="home")
START = datetime(2026, 8, 1, 0, 0, tzinfo=TZ)
END = datetime(2026, 8, 15, 0, 0, tzinfo=TZ)
DURING = datetime(2026, 8, 5, 12, 0, tzinfo=TZ)


def _engine(exception: ScheduleException, *extra) -> ScheduleEngine:
    rule = ExceptionRule()
    rule.add(exception)
    return ScheduleEngine(
        child=CHILD, timezone="Europe/Paris", rules=[DefaultRule(), rule, *extra]
    )


def test_coordinates_give_position_and_label() -> None:
    position = position_from_metadata(
        {"latitude": 43.2965, "longitude": 5.3698},
        "grandparents",
        {"grandparents": "At the grandparents"},
    )
    assert position is not None
    assert (position.latitude, position.longitude) == (43.2965, 5.3698)
    assert position.location_name == "At the grandparents"


def test_label_falls_back_to_default_display() -> None:
    position = position_from_metadata({"latitude": 1, "longitude": 2}, "grandparents")
    assert position is not None
    assert position.location_name == "Grandparents"


def test_no_coordinates_keeps_zone_behaviour() -> None:
    assert position_from_metadata({}, "home") is None
    assert position_from_metadata(None, "home") is None
    assert position_from_metadata({"assigned_source": "weekly"}, "home") is None


def test_partial_coordinates_are_ignored() -> None:
    assert position_from_metadata({"latitude": 1.0}, "home") is None
    assert position_from_metadata({"longitude": 1.0}, "home") is None


def test_zero_coordinates_are_valid() -> None:
    position = position_from_metadata({"latitude": 0.0, "longitude": 0.0}, "x")
    assert position is not None


def test_exception_rule_puts_coordinates_in_metadata() -> None:
    engine = _engine(
        ScheduleException(
            location="grandparents",
            start=START,
            end=END,
            latitude=43.2965,
            longitude=5.3698,
        )
    )
    result = engine.evaluate(DURING)
    assert result.source == "exception"
    assert result.metadata == {"latitude": 43.2965, "longitude": 5.3698}


def test_exception_without_coordinates_has_empty_metadata() -> None:
    engine = _engine(ScheduleException(location="grandparents", start=START, end=END))
    assert engine.evaluate(DURING).metadata == {}


def test_manual_override_drops_exception_position() -> None:
    override = ManualOverrideRule(
        override=ManualOverride(location="home", start=DURING)
    )
    engine = _engine(
        ScheduleException(
            location="grandparents", start=START, end=END, latitude=1.0, longitude=2.0
        ),
        override,
    )
    result = engine.evaluate(DURING)
    assert result.source == "manual_override"
    assert "latitude" not in result.metadata
