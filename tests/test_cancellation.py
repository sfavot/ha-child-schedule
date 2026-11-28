"""Tests for finding and cancelling the next period away from the default."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.child_schedule.engine import ScheduleEngine
from custom_components.child_schedule.models import Child
from custom_components.child_schedule.rules import (
    EXCEPTION_ORIGIN_CANCELLATION,
    ExceptionRule,
    ManualOverride,
    ManualOverrideRule,
    ScheduleException,
    pending_cancellations,
    pending_exceptions,
)
from custom_components.child_schedule.runtime_state import (
    RuntimeState,
    runtime_from_dict,
    runtime_to_dict,
)
from custom_components.child_schedule.schedule_builder import (
    build_rules,
    default_schedule_config,
)

TZ = ZoneInfo("Europe/Paris")
CHILD = Child(id="alex", name="Alex", default_location="home")

# Wednesdays 09:00-18:00 at the father's, odd ISO weeks only.
# 2026-12-02 is in week 49 (odd), 2026-12-09 in week 50 (even).
WED_ODD = datetime(2026, 12, 2, 9, 0, tzinfo=TZ), datetime(2026, 12, 2, 18, 0, tzinfo=TZ)
NEXT_WED_ODD = (
    datetime(2026, 12, 16, 9, 0, tzinfo=TZ),
    datetime(2026, 12, 16, 18, 0, tzinfo=TZ),
)


def _engine(extra_rules: list | None = None) -> ScheduleEngine:
    config = default_schedule_config()
    config["locations"] = ["home", "school", "father"]
    config["weekly_slots"] = [
        {
            "location": "father",
            "start_day": 2,
            "start_time": "09:00",
            "end_day": 2,
            "end_time": "18:00",
            "week_parity": "odd",
        }
    ]
    rules = build_rules(config)
    rules.extend(extra_rules or [])
    return ScheduleEngine(child=CHILD, timezone="Europe/Paris", rules=rules)


def _exception_rule(engine: ScheduleEngine) -> ExceptionRule:
    return next(rule for rule in engine.rules if isinstance(rule, ExceptionRule))


def test_future_period_is_found_whole() -> None:
    engine = _engine()
    now = datetime(2026, 11, 28, 12, 0, tzinfo=TZ)
    period = engine.next_cancellable_period(now)
    assert period is not None
    assert (period.start, period.end) == WED_ODD
    assert period.location == "father"
    assert period.in_progress is False


def test_period_in_progress_starts_now() -> None:
    engine = _engine()
    now = datetime(2026, 12, 2, 11, 30, tzinfo=TZ)
    period = engine.next_cancellable_period(now)
    assert period is not None
    assert period.start == now
    assert period.end == WED_ODD[1]
    assert period.in_progress is True


def test_period_already_covered_by_exception_is_skipped() -> None:
    engine = _engine()
    _exception_rule(engine).add(
        ScheduleException(location="home", start=WED_ODD[0], end=WED_ODD[1])
    )
    period = engine.next_cancellable_period(datetime(2026, 11, 28, 12, 0, tzinfo=TZ))
    assert period is not None
    assert (period.start, period.end) == NEXT_WED_ODD


def test_period_covered_by_manual_override_is_skipped() -> None:
    override = ManualOverrideRule()
    override.set_override(
        ManualOverride(location="father", start=WED_ODD[0], end=WED_ODD[1])
    )
    engine = _engine([override])
    period = engine.next_cancellable_period(datetime(2026, 11, 28, 12, 0, tzinfo=TZ))
    assert period is not None
    assert (period.start, period.end) == NEXT_WED_ODD


def test_cancelling_makes_the_next_search_move_on() -> None:
    engine = _engine()
    now = datetime(2026, 11, 28, 12, 0, tzinfo=TZ)
    first = engine.next_cancellable_period(now)
    assert first is not None
    _exception_rule(engine).add(
        ScheduleException(
            location=CHILD.default_location,
            start=first.start,
            end=first.end,
            origin=EXCEPTION_ORIGIN_CANCELLATION,
        )
    )
    assert engine.evaluate(WED_ODD[0] + timedelta(hours=1)).effective_location == "home"
    second = engine.next_cancellable_period(now)
    assert second is not None
    assert (second.start, second.end) == NEXT_WED_ODD


def test_nothing_to_cancel_returns_none() -> None:
    engine = ScheduleEngine(
        child=CHILD, timezone="Europe/Paris", rules=build_rules(default_schedule_config())
    )
    assert engine.next_cancellable_period(datetime(2026, 11, 28, 12, 0, tzinfo=TZ)) is None


def test_period_beyond_horizon_is_not_offered() -> None:
    engine = _engine()
    now = datetime(2026, 11, 28, 12, 0, tzinfo=TZ)
    assert engine.next_cancellable_period(now, horizon=timedelta(days=2)) is None


def test_long_period_running_past_the_window_is_returned_whole() -> None:
    config = default_schedule_config()
    config["locations"] = ["home", "school", "father"]
    config["date_ranges"] = [
        {
            "location": "father",
            "start": "2026-12-10T09:00",
            "end": "2027-01-20T18:00",
            "reason": "long stay",
        }
    ]
    engine = ScheduleEngine(
        child=CHILD, timezone="Europe/Paris", rules=build_rules(config)
    )
    period = engine.next_cancellable_period(datetime(2026, 11, 28, 12, 0, tzinfo=TZ))
    assert period is not None
    assert period.start == datetime(2026, 12, 10, 9, 0, tzinfo=TZ)
    assert period.end == datetime(2027, 1, 20, 18, 0, tzinfo=TZ)


def _cancellation(start: datetime, end: datetime) -> ScheduleException:
    return ScheduleException(
        location="home", start=start, end=end, origin=EXCEPTION_ORIGIN_CANCELLATION
    )


def test_pending_cancellations_keep_manual_and_past_exceptions_out() -> None:
    now = datetime(2026, 12, 2, 11, 0, tzinfo=TZ)
    past = _cancellation(now - timedelta(days=14), now - timedelta(days=14, hours=-9))
    current = _cancellation(*WED_ODD)
    upcoming = _cancellation(*NEXT_WED_ODD)
    manual = ScheduleException(location="home", start=NEXT_WED_ODD[0], end=NEXT_WED_ODD[1])
    exceptions = [upcoming, manual, past, current]

    assert pending_cancellations(exceptions, now) == [current, upcoming]
    pending = pending_exceptions(exceptions, now)
    assert pending[0] is current
    assert {item.id for item in pending} == {current.id, manual.id, upcoming.id}


def test_pending_exceptions_accept_naive_datetimes() -> None:
    now = datetime(2026, 12, 2, 11, 0, tzinfo=TZ)
    naive = ScheduleException(
        location="home", start=datetime(2026, 12, 2, 9, 0), end=datetime(2026, 12, 2, 18, 0)
    )
    assert pending_exceptions([naive], now) == [naive]


def test_origin_survives_persistence_and_old_data_has_none() -> None:
    state = RuntimeState(exceptions=[_cancellation(*WED_ODD)])
    restored = runtime_from_dict(runtime_to_dict(state))
    assert restored.exceptions[0].origin == EXCEPTION_ORIGIN_CANCELLATION

    legacy = {
        "exceptions": [
            {
                "id": "old",
                "location": "home",
                "start": WED_ODD[0].isoformat(),
                "end": WED_ODD[1].isoformat(),
            }
        ]
    }
    assert runtime_from_dict(legacy).exceptions[0].origin is None
