"""DataUpdateCoordinator for the Child Schedule integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import DOMAIN, UPDATE_INTERVAL
from .engine import CancellablePeriod, ScheduleEngine
from .models import ScheduleResult, TimelineSegment
from .rules import (
    EXCEPTION_ORIGIN_CANCELLATION,
    ExceptionRule,
    ManualOverride,
    ManualOverrideRule,
    ScheduleException,
    UnknownExceptionError,
    merge_exception,
    pending_cancellations,
    pending_exceptions,
)
from .runtime_state import RuntimeState
from .runtime_store import ChildScheduleRuntimeStore
from .utils.datetime import iso_week

if TYPE_CHECKING:
    pass

_LOGGER = logging.getLogger(__name__)

CANCELLATION_REASON = "Period cancelled"
"""Reason stored on exceptions created by "cancel next period" (origin marks them)."""

type ChildScheduleConfigEntry = ConfigEntry[ChildScheduleCoordinator]


@dataclass(slots=True)
class ChildScheduleData:
    """Data exposed to entities by the coordinator."""

    result: ScheduleResult
    next_change: datetime | None
    iso_week: int
    school_holiday_source: str
    assigned_segment: TimelineSegment | None = None
    exceptions: list[ScheduleException] = field(default_factory=list)
    next_cancellable: CancellablePeriod | None = None


class ChildScheduleCoordinator(DataUpdateCoordinator[ChildScheduleData]):
    """Evaluates the schedule engine periodically."""

    config_entry: ChildScheduleConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ChildScheduleConfigEntry,
        engine: ScheduleEngine,
        school_holiday_source: str,
        location_labels: dict[str, str] | None = None,
        location_zones: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{engine.child.id}",
            update_interval=UPDATE_INTERVAL,
        )
        self.engine = engine
        self.school_holiday_source = school_holiday_source
        self.location_labels = location_labels or {}
        self.location_zones = location_zones or {}
        self._runtime_store = ChildScheduleRuntimeStore(hass, config_entry.entry_id)
        self._cached_next_change: datetime | None = None

    @property
    def child_id(self) -> str:
        return self.engine.child.id

    @property
    def child_name(self) -> str:
        return self.engine.child.name

    async def async_load_runtime(self) -> None:
        """Load persisted overrides and exceptions into the engine."""
        state = await self._runtime_store.async_load()
        self._apply_runtime_state(state)

    def _apply_runtime_state(self, state: RuntimeState) -> None:
        override_rule = self._override_rule()
        if override_rule is not None:
            if state.override is not None:
                override_rule.set_override(state.override)
            else:
                override_rule.clear_override()
        exception_rule = self._exception_rule()
        if exception_rule is not None:
            exception_rule.set_exceptions(state.exceptions)
        self._invalidate_next_change_cache()

    def _invalidate_next_change_cache(self) -> None:
        self._cached_next_change = None

    async def _async_update_data(self) -> ChildScheduleData:
        now = dt_util.now()
        return await self.hass.async_add_executor_job(self._compute, now)

    def _compute(self, now: datetime) -> ChildScheduleData:
        result = self.engine.evaluate(now)
        if self._cached_next_change is not None and now < self._cached_next_change:
            next_change = self._cached_next_change
        else:
            next_change = self.engine.next_change(now)
            self._cached_next_change = next_change
        return ChildScheduleData(
            result=result,
            next_change=next_change,
            iso_week=iso_week(now.date()),
            school_holiday_source=self.school_holiday_source,
            assigned_segment=self.engine.assigned_segment_at(now),
            exceptions=self._pending_exceptions(now),
            next_cancellable=self.engine.next_cancellable_period(now),
        )

    def _pending_exceptions(self, now: datetime) -> list[ScheduleException]:
        rule = self._exception_rule()
        return pending_exceptions(list(rule.exceptions), now) if rule else []

    async def async_get_next_cancellable_period(self) -> CancellablePeriod | None:
        """Return the period that "cancel next period" would cancel."""
        now = dt_util.now()
        return await self.hass.async_add_executor_job(
            self.engine.next_cancellable_period, now
        )

    async def async_get_timeline(
        self, start: datetime, end: datetime
    ) -> list[TimelineSegment]:
        """Return the effective schedule timeline between two datetimes."""
        return await self.hass.async_add_executor_job(
            self.engine.timeline, start, end
        )

    async def async_get_calendar_timeline(
        self, start: datetime, end: datetime
    ) -> list[TimelineSegment]:
        """Return custody segments for the calendar (assigned location only)."""
        return await self.hass.async_add_executor_job(
            self.engine.assigned_timeline, start, end
        )

    async def async_get_runtime_state(self) -> RuntimeState:
        return await self._runtime_store.async_load()

    def _override_rule(self) -> ManualOverrideRule | None:
        for rule in self.engine.rules:
            if isinstance(rule, ManualOverrideRule):
                return rule
        return None

    def _exception_rule(self) -> ExceptionRule | None:
        for rule in self.engine.rules:
            if isinstance(rule, ExceptionRule):
                return rule
        return None

    async def _async_refresh_now(self) -> None:
        """Refresh the entities right away after a change.

        ``async_request_refresh`` is debounced (10 s cooldown, leading edge
        only): a second change within the cooldown of the first one would only
        reach the entities once the cooldown ends. A change made by a service
        call must show immediately, so refresh without the debouncer.
        """
        await self.async_refresh()

    async def async_set_override(self, override: ManualOverride) -> None:
        """Set the manual override, persist it, and refresh."""
        rule = self._override_rule()
        if rule is None:
            raise ValueError("No manual override rule configured for this child")
        await self._runtime_store.async_set_override(override)
        rule.set_override(override)
        self._invalidate_next_change_cache()
        await self._async_refresh_now()

    async def async_clear_override(self) -> None:
        """Clear the manual override, persist, and refresh."""
        rule = self._override_rule()
        if rule is None:
            return
        await self._runtime_store.async_clear_override()
        rule.clear_override()
        self._invalidate_next_change_cache()
        await self._async_refresh_now()

    async def async_add_exception(self, exception: ScheduleException) -> str:
        """Add a persisted exception and refresh."""
        rule = self._exception_rule()
        if rule is None:
            raise ValueError("No exception rule configured for this child")
        await self._runtime_store.async_add_exception(exception)
        rule.add(exception)
        self._invalidate_next_change_cache()
        await self._async_refresh_now()
        return exception.id

    async def async_update_exception(
        self, exception_id: str, **changes: Any
    ) -> ScheduleException:
        """Edit an exception in place, persist it and refresh.

        ``changes`` are the keyword arguments of :func:`merge_exception`
        (``location``, ``start``, ``end``, ``reason``, ``latitude``,
        ``longitude``, ``clear_position``). The id, the origin and the position
        in the list are kept. Raises :class:`UnknownExceptionError` for an
        unknown id and :class:`ExceptionPeriodError` when the result does not
        start before it ends.
        """
        rule = self._exception_rule()
        if rule is None:
            raise ValueError("No exception rule configured for this child")
        existing = next(
            (item for item in rule.exceptions if item.id == exception_id), None
        )
        if existing is None:
            raise UnknownExceptionError(exception_id)
        updated = merge_exception(existing, **changes)
        await self._runtime_store.async_update_exception(updated)
        rule.replace(updated)
        self._invalidate_next_change_cache()
        await self._async_refresh_now()
        return updated

    async def async_remove_exceptions(self, exception_ids: set[str]) -> None:
        """Remove persisted exceptions and refresh."""
        rule = self._exception_rule()
        if rule is None:
            return
        await self._runtime_store.async_remove_exceptions(exception_ids)
        for exception_id in exception_ids:
            rule.remove(exception_id)
        self._invalidate_next_change_cache()
        await self._async_refresh_now()

    async def async_cancel_next_period(self) -> ScheduleException:
        """Put the default location back on the next period away from it.

        Adds a persisted exception covering exactly that period (from now when
        it is already in progress). Raises when there is nothing to cancel.
        """
        period = await self.async_get_next_cancellable_period()
        if period is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="no_cancellable_period",
                translation_placeholders={"child": self.child_name},
            )
        exception = ScheduleException(
            location=self.engine.child.default_location,
            start=period.start,
            end=period.end,
            reason=CANCELLATION_REASON,
            origin=EXCEPTION_ORIGIN_CANCELLATION,
        )
        await self.async_add_exception(exception)
        return exception

    async def async_restore_schedule(self) -> list[ScheduleException]:
        """Remove the in-progress and upcoming cancellations.

        Exceptions entered by hand are left alone. Raises when there is no
        cancellation to remove, so a button press never fails silently.
        """
        rule = self._exception_rule()
        cancellations = (
            pending_cancellations(list(rule.exceptions), dt_util.now()) if rule else []
        )
        if not cancellations:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="nothing_to_restore",
                translation_placeholders={"child": self.child_name},
            )
        await self.async_remove_exceptions({item.id for item in cancellations})
        return cancellations
