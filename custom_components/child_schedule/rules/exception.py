"""One-off exception rule."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import uuid4

from ..models import ScheduleContext, ScheduleResult
from ..utils.datetime import normalize_datetime
from .base import ScheduleRule

POSITION_LATITUDE = "latitude"
POSITION_LONGITUDE = "longitude"
"""Keys of the map position in :attr:`ScheduleResult.metadata`."""

EXCEPTION_ORIGIN_CANCELLATION = "cancellation"
"""Origin marker of exceptions created by "cancel next period"."""


@dataclass(slots=True)
class ScheduleException:
    """A one-off exception to the planned schedule (end exclusive).

    ``origin`` is ``None`` for exceptions entered by hand and a stable marker
    (e.g. :data:`EXCEPTION_ORIGIN_CANCELLATION`) for those created by the
    integration itself, so they can be recognised later.

    ``latitude`` and ``longitude`` are optional and set together: the point
    where the child shows on the map while the exception applies.
    """

    location: str
    start: datetime
    end: datetime
    reason: str | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    origin: str | None = None
    latitude: float | None = None
    longitude: float | None = None

    @property
    def has_position(self) -> bool:
        """Whether the exception carries a point on the map."""
        return self.latitude is not None and self.longitude is not None


class UnknownExceptionError(LookupError):
    """Raised when no exception has the requested id."""

    def __init__(self, exception_id: str) -> None:
        super().__init__(exception_id)
        self.exception_id = exception_id


class ExceptionPeriodError(ValueError):
    """Raised when an exception would not start before it ends."""


def replace_exception(
    exceptions: Iterable[ScheduleException], updated: ScheduleException
) -> list[ScheduleException]:
    """Return the list with the exception of the same id replaced in place.

    The position in the list is kept (the first matching exception wins when
    evaluating, so an edit must not reorder them) and so is ``origin``.
    Raises :class:`UnknownExceptionError` when the id is not in the list.
    """
    result = list(exceptions)
    for index, item in enumerate(result):
        if item.id == updated.id:
            result[index] = replace(updated, origin=item.origin)
            return result
    raise UnknownExceptionError(updated.id)


def merge_exception(
    existing: ScheduleException,
    *,
    location: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    reason: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    clear_position: bool = False,
) -> ScheduleException:
    """Apply a partial edit to an exception and validate the result.

    ``None`` leaves a field unchanged, except that an empty ``reason`` clears
    it. A latitude/longitude pair replaces the map point; ``clear_position``
    removes it. Raises :class:`ExceptionPeriodError` when the merged period does
    not start before it ends.
    """
    if (latitude is None) != (longitude is None):
        raise ValueError("latitude and longitude must be set together")
    merged = replace(
        existing,
        location=location if location is not None else existing.location,
        start=start if start is not None else existing.start,
        end=end if end is not None else existing.end,
        reason=(reason or None) if reason is not None else existing.reason,
    )
    if clear_position:
        merged = replace(merged, latitude=None, longitude=None)
    elif latitude is not None:
        merged = replace(merged, latitude=latitude, longitude=longitude)
    if merged.start >= merged.end:
        raise ExceptionPeriodError("start must be before end")
    return merged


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

    def replace(self, exception: ScheduleException) -> None:
        """Replace the exception of the same id, keeping its position."""
        self.exceptions = replace_exception(self.exceptions, exception)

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
                metadata: dict[str, float] = {}
                if exception.has_position:
                    metadata = {
                        POSITION_LATITUDE: exception.latitude,
                        POSITION_LONGITUDE: exception.longitude,
                    }
                return ScheduleResult(
                    effective_location=exception.location,
                    assigned_location=exception.location,
                    source=self.id,
                    reason=exception.reason,
                    priority=self.priority,
                    period_start=slot_start,
                    period_end=slot_end,
                    metadata=metadata,
                )
        return None
