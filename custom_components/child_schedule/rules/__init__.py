"""Generic schedule rules."""

from .base import DefaultRule, ScheduleRule
from .date_range import DateRangeRule, DateRangeSlot
from .exception import (
    EXCEPTION_ORIGIN_CANCELLATION,
    ExceptionPeriodError,
    ExceptionRule,
    ScheduleException,
    UnknownExceptionError,
    merge_exception,
    pending_cancellations,
    pending_exceptions,
    replace_exception,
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
    "ExceptionPeriodError",
    "ExceptionRule",
    "ManualOverride",
    "ManualOverrideRule",
    "ScheduleException",
    "ScheduleRule",
    "SchoolRule",
    "UnknownExceptionError",
    "VacationAlternationRule",
    "WeeklyScheduleRule",
    "WeeklySlot",
    "merge_exception",
    "pending_cancellations",
    "pending_exceptions",
    "replace_exception",
]
