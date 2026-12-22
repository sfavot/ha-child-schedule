"""Tests for editing one-off exceptions and for the persistence guarantees."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.child_schedule.models import Child, ScheduleContext
from custom_components.child_schedule.rules import (
    EXCEPTION_ORIGIN_CANCELLATION,
    ExceptionPeriodError,
    ExceptionRule,
    ScheduleException,
    UnknownExceptionError,
    merge_exception,
    replace_exception,
)
from custom_components.child_schedule.runtime_state import (
    RuntimeState,
    runtime_from_dict,
    runtime_to_dict,
)
from custom_components.child_schedule.runtime_store import ChildScheduleRuntimeStore

TZ = ZoneInfo("Europe/Paris")
CHILD = Child(id="alex", name="Alex", default_location="home")
START = datetime(2026, 8, 1, 9, 0, tzinfo=TZ)
END = datetime(2026, 8, 3, 9, 0, tzinfo=TZ)


def _exc(exc_id: str, location: str = "camp", **kwargs) -> ScheduleException:
    return ScheduleException(
        id=exc_id,
        location=location,
        start=kwargs.pop("start", START),
        end=kwargs.pop("end", END),
        **kwargs,
    )


def test_replace_keeps_id_order_and_origin() -> None:
    items = [
        _exc("a"),
        _exc("b", origin=EXCEPTION_ORIGIN_CANCELLATION),
        _exc("c"),
    ]
    edited = replace_exception(items, _exc("b", location="grandparents"))
    assert [item.id for item in edited] == ["a", "b", "c"]
    assert edited[1].location == "grandparents"
    assert edited[1].origin == EXCEPTION_ORIGIN_CANCELLATION
    assert items[1].location == "camp"  # input list untouched


def test_replace_unknown_id_raises() -> None:
    with pytest.raises(UnknownExceptionError):
        replace_exception([_exc("a")], _exc("zzz"))


def test_merge_changes_only_given_fields_and_can_clear_position() -> None:
    existing = _exc("a", reason="trip", latitude=43.0, longitude=5.0)
    merged = merge_exception(existing, location="grandparents")
    assert (merged.location, merged.reason) == ("grandparents", "trip")
    assert (merged.latitude, merged.longitude) == (43.0, 5.0)
    assert merged.start == START and merged.id == "a"

    moved = merge_exception(existing, latitude=1.5, longitude=2.5)
    assert (moved.latitude, moved.longitude) == (1.5, 2.5)

    cleared = merge_exception(existing, clear_position=True, reason="")
    assert cleared.has_position is False
    assert cleared.reason is None


def test_merge_validates_period_after_merge() -> None:
    existing = _exc("a")
    with pytest.raises(ExceptionPeriodError):
        merge_exception(existing, start=END + timedelta(hours=1))
    with pytest.raises(ExceptionPeriodError):
        merge_exception(existing, end=START)
    with pytest.raises(ValueError):
        merge_exception(existing, latitude=1.0)


def test_state_update_roundtrip_through_serialization() -> None:
    state = RuntimeState(
        exceptions=[_exc("a"), _exc("b", latitude=1.0, longitude=2.0), _exc("c")]
    )
    state.exceptions = replace_exception(
        state.exceptions, merge_exception(state.exceptions[1], clear_position=True)
    )
    restored = runtime_from_dict(runtime_to_dict(state))
    assert [item.id for item in restored.exceptions] == ["a", "b", "c"]
    assert restored.exceptions[1].has_position is False


def test_evaluate_after_update_uses_first_match_and_new_values() -> None:
    rule = ExceptionRule(exceptions=[_exc("a", "camp"), _exc("b", "school")])
    moment = START + timedelta(hours=1)
    context = ScheduleContext(child=CHILD, timezone="Europe/Paris", now=moment)
    assert rule.evaluate(moment, context).effective_location == "camp"

    # Editing the first one must not push it behind the second.
    rule.replace(merge_exception(rule.exceptions[0], location="grandparents"))
    assert rule.evaluate(moment, context).effective_location == "grandparents"

    rule.replace(merge_exception(rule.exceptions[0], start=END, end=END + timedelta(days=1)))
    assert rule.evaluate(moment, context).effective_location == "school"
    with pytest.raises(UnknownExceptionError):
        rule.replace(_exc("nope"))


class _FakeStore:
    """In-memory stand-in for homeassistant.helpers.storage.Store (yields like it)."""

    def __init__(self) -> None:
        self.data: dict | None = None

    async def async_load(self) -> dict | None:
        snapshot = self.data
        await asyncio.sleep(0)
        return snapshot

    async def async_save(self, data: dict) -> None:
        await asyncio.sleep(0)
        self.data = data


def _store() -> ChildScheduleRuntimeStore:
    store = ChildScheduleRuntimeStore.__new__(ChildScheduleRuntimeStore)
    store._store = _FakeStore()
    store._lock = asyncio.Lock()
    return store


def test_store_concurrent_mutations_do_not_lose_changes() -> None:
    """Read-modify-write races: both adds, and an add during a remove, must survive."""

    async def scenario() -> list[str]:
        store = _store()
        await store.async_add_exception(_exc("x"))
        await asyncio.gather(
            store.async_remove_exceptions({"x"}),
            store.async_add_exception(_exc("y")),
            store.async_add_exception(_exc("z")),
        )
        return [item.id for item in (await store.async_load()).exceptions]

    assert sorted(asyncio.run(scenario())) == ["y", "z"]


def test_store_update_in_place() -> None:
    async def scenario() -> RuntimeState:
        store = _store()
        for exc_id in ("a", "b", "c"):
            await store.async_add_exception(_exc(exc_id, origin=exc_id))
        await store.async_update_exception(_exc("b", "grandparents"))
        with pytest.raises(UnknownExceptionError):
            await store.async_update_exception(_exc("zzz"))
        return await store.async_load()

    state = asyncio.run(scenario())
    assert [item.id for item in state.exceptions] == ["a", "b", "c"]
    assert state.exceptions[1].location == "grandparents"
    assert state.exceptions[1].origin == "b"


def test_coordinator_mutations_refresh_without_debouncer() -> None:
    """Regression: a debounced refresh left the entities stale after back-to-back calls.

    ``async_request_refresh`` runs the first call at once, then defers any call
    made within the 10 s cooldown to the end of it. remove_exception followed by
    add_exception therefore left the sensor unchanged for ~10 s.
    """
    source = Path("custom_components/child_schedule/coordinator.py").read_text()
    calls = [
        node.attr
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Attribute) and node.attr == "async_request_refresh"
    ]
    assert calls == []
