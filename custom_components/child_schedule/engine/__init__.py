"""Pure schedule engine (no Home Assistant dependency)."""

from .cancellation import CancellablePeriod, find_next_cancellable_period
from .engine import ScheduleEngine
from .evaluator import evaluate_rules
from .timeline import (
    build_assigned_timeline,
    build_timeline,
    collect_transition_times,
    find_next_change,
)

__all__ = [
    "CancellablePeriod",
    "ScheduleEngine",
    "build_assigned_timeline",
    "build_timeline",
    "collect_transition_times",
    "evaluate_rules",
    "find_next_cancellable_period",
    "find_next_change",
]
