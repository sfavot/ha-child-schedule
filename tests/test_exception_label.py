"""Tests for the one-line summary of exceptions in the options editor."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("homeassistant")  # options_flow/__init__ imports the flow

from custom_components.child_schedule.options_flow.labels import (  # noqa: E402
    format_exception_label,
    get_editor_labels,
)
from custom_components.child_schedule.rules import ScheduleException  # noqa: E402

TZ = ZoneInfo("Europe/Paris")


def _exception(**kwargs) -> ScheduleException:
    return ScheduleException(
        location="grandparents",
        start=datetime(2026, 8, 1, 9, 0, tzinfo=TZ),
        end=datetime(2026, 8, 15, 18, 0, tzinfo=TZ),
        **kwargs,
    )


def test_label_without_position_has_no_marker() -> None:
    label = format_exception_label(
        _exception(), get_editor_labels("fr"), {"grandparents": "Grandparents"}
    )
    assert label.startswith("Grandparents: ")
    assert "carte" not in label


def test_label_with_position_has_marker() -> None:
    exception = _exception(latitude=43.2965, longitude=5.3698, reason="vacances")
    assert format_exception_label(exception, get_editor_labels("fr")).endswith(
        "(vacances) [sur la carte]"
    )
    assert format_exception_label(exception, get_editor_labels("en")).endswith(
        "[on the map]"
    )
