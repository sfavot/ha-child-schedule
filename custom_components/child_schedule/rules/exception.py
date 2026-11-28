"""One-off exception rule."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from ..models import ScheduleContext, ScheduleResult
from ..utils.datetime import normalize_datetime
from .base import ScheduleRule

EXCEPTION_ORIGIN_CANCELLATION = "cancellation"
"""Origin marker of exceptions created by "cancel next period"."""


@dataclass(slots=True)
class ScheduleException:
    """A one-off exception to the planned schedule (end exclusive).

    ``origin`` is ``None`` for exceptions entered by hand and a stable marker
    (e.g. :data:`EXCEPTION_ORIGIN_CANCELLATION`) for those created by the
    integration itself, so they can be recognised later.
    """

    location: str
    start: datetime
    end: datetime
    reason: str | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    origin: str | None = None


def pending_exceptions(
    exceptions: Iterable[ScheduleException], now: datetime
) -> list[ScheduleException]:
    """Return the exceptions in progress or upcoming at ``now``, soonest first."""
    assert now.tzinfo is not None
    tz = now.tzinfo
    pending = [item for item in exceptions if normalize_datetime(item.end, tz) > now]
    return sorted(pending, key=lambda item: normalize_datetime(item.start, tz))


def pending_cancellations(
    exceptions: Iterable[ScheduleException], now: datetime
) -> list[ScheduleException]:
    """Return the in-progress or upcoming exceptions made by "cancel next period"."""
    return [
        item
        for item in pending_exceptions(exceptions, now)
        if item.origin == EXCEPTION_ORIGIN_CANCELLATION
    ]


@dataclass
class ExceptionRule(ScheduleRule):
    """Applies one-off exceptions on top of the planned schedule."""

    id: str = "exception"
    exceptions: list[ScheduleException] = field(default_factory=list)
    priority: int = 80

    def set_exceptions(self, exceptions: list[ScheduleException]) -> None:
        self.exceptions = list(exceptions)

    def add(self, exception: ScheduleException) -> None:
        self.exceptions.append(exception)

    def remove(self, exception_id: str) -> None:
        self.exceptions = [item for item in self.exceptions if item.id != exception_id]

    def transition_times(
        self,
        start: datetime,
        end: datetime,
        context: ScheduleContext,
    ) -> list[datetime]:
        assert start.tzinfo is not None
        times: list[datetime] = []
        for exception in self.exceptions:
            slot_start = normalize_datetime(exception.start, start.tzinfo)
            slot_end = normalize_datetime(exception.end, start.tzinfo)
            for moment in (slot_start, slot_end):
                if start < moment <= end:
                    times.append(moment)
        return times

    def evaluate(self, dt: datetime, context: ScheduleContext) -> ScheduleResult | None:
        assert dt.tzinfo is not None
        for exception in self.exceptions:
            slot_start = normalize_datetime(exception.start, dt.tzinfo)
            slot_end = normalize_datetime(exception.end, dt.tzinfo)
            if slot_start <= dt < slot_end:
                return ScheduleResult(
                    effective_location=exception.location,
                    assigned_location=exception.location,
                    source=self.id,
                    reason=exception.reason,
                    priority=self.priority,
                    period_start=slot_start,
                    period_end=slot_end,
                )
        return None
