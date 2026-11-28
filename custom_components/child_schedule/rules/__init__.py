"""Generic schedule rules."""

from .base import DefaultRule, ScheduleRule
from .date_range import DateRangeRule, DateRangeSlot
from .exception import (
    EXCEPTION_ORIGIN_CANCELLATION,
    ExceptionRule,
    ScheduleException,
    pending_cancellations,
    pending_exceptions,
)
from .override import ManualOverride, ManualOverrideRule
from .school import SchoolRule
from .vacation import VacationAlternationRule
from .weekly import WeeklyScheduleRule, WeeklySlot

__all__ = [
    "EXCEPTION_ORIGIN_CANCELLATION",
    "DateRangeRule",
    "DateRangeSlot",
    "DefaultRule",
    "ExceptionRule",
    "ManualOverride",
    "ManualOverrideRule",
    "ScheduleException",
    "ScheduleRule",
    "SchoolRule",
    "VacationAlternationRule",
    "WeeklyScheduleRule",
    "WeeklySlot",
    "pending_cancellations",
    "pending_exceptions",
]
