"""Find the next planned period away from the default location."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..models import TimelineSegment
from ..rules.exception import ExceptionRule
from ..rules.override import ManualOverrideRule

CANCEL_SEARCH_HORIZON = timedelta(days=31)
"""How far ahead a period may start to be offered for cancellation."""

_EXTENSION_STEP = timedelta(days=7)
_MAX_EXTENSION = timedelta(days=90)
"""A period running past the window is followed up to this far to find its end."""

_COVERING_SOURCES = frozenset({ExceptionRule.id, ManualOverrideRule.id})

TimelineBuilder = Callable[[datetime, datetime], list[TimelineSegment]]


@dataclass(frozen=True, slots=True)
class CancellablePeriod:
    """A planned period away from the default location (end exclusive).

    ``start`` is clamped to ``now`` when the period is already in progress.
    """

    start: datetime
    end: datetime
    location: str
    in_progress: bool


@dataclass(slots=True)
class _Block:
    start: datetime
    end: datetime
    location: str
    covered: bool


def _blocks(segments: list[TimelineSegment]) -> list[_Block]:
    """Merge consecutive segments sharing the same assigned location.

    Segments that only differ by effective location (school hours) belong to
    the same period. Segments decided by an exception or an override stay
    apart so a planned period is never mixed with a covered one.
    """
    blocks: list[_Block] = []
    for segment in segments:
        result = segment.result
        covered = result.source in _COVERING_SOURCES
        previous = blocks[-1] if blocks else None
        if (
            previous is not None
            and previous.location == result.assigned_location
            and previous.covered == covered
            and previous.end == segment.start
        ):
            previous.end = segment.end
        else:
            blocks.append(
                _Block(
                    start=segment.start,
                    end=segment.end,
                    location=result.assigned_location,
                    covered=covered,
                )
            )
    return blocks


def find_next_cancellable_period(
    timeline: TimelineBuilder,
    default_location: str,
    now: datetime,
    horizon: timedelta = CANCEL_SEARCH_HORIZON,
) -> CancellablePeriod | None:
    """Return the period in progress or next to start away from the default.

    Periods already covered by an exception or a manual override are skipped.
    A period starting within ``horizon`` is returned whole, even if it ends
    after that horizon.
    """
    limit = now + horizon
    extension = timedelta(0)
    while extension <= _MAX_EXTENSION:
        window_end = limit + extension
        for block in _blocks(timeline(now, window_end)):
            if block.covered or block.location == default_location:
                continue
            if block.start >= limit:
                return None
            if block.end >= window_end and extension < _MAX_EXTENSION:
                break  # may continue past the window: widen it and retry
            return CancellablePeriod(
                start=max(block.start, now),
                end=block.end,
                location=block.location,
                in_progress=block.start <= now,
            )
        else:
            return None
        extension += _EXTENSION_STEP
    return None
