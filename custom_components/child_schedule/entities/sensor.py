"""Sensor entities for the Child Schedule integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..const import ATTR_EXCEPTIONS, ATTR_NEXT_CANCELLABLE_PERIOD
from ..coordinator import ChildScheduleConfigEntry, ChildScheduleCoordinator
from ..entity import ChildScheduleEntity
from ..runtime_state import exception_to_dict


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChildScheduleConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensor platform."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            LocationSensor(coordinator),
            AssignedLocationSensor(coordinator),
            NextChangeSensor(coordinator),
        ]
    )


class LocationSensor(ChildScheduleEntity, SensorEntity):
    """Current effective location of the child."""

    _platform_domain = "sensor"

    _attr_translation_key = "location"

    def __init__(self, coordinator: ChildScheduleCoordinator) -> None:
        super().__init__(coordinator, "location")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.result.effective_location

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Add the pending exceptions and the period the cancel button targets."""
        data = self.coordinator.data
        period = data.next_cancellable
        return {
            **super().extra_state_attributes,
            ATTR_EXCEPTIONS: [
                {
                    key: value
                    for key, value in exception_to_dict(item).items()
                    if value is not None or key not in ("latitude", "longitude")
                }
                for item in data.exceptions
            ],
            ATTR_NEXT_CANCELLABLE_PERIOD: (
                {
                    "location": period.location,
                    "start": period.start.isoformat(),
                    "end": period.end.isoformat(),
                    "in_progress": period.in_progress,
                }
                if period
                else None
            ),
        }


class AssignedLocationSensor(ChildScheduleEntity, SensorEntity):
    """Current assigned (planned) location of the child."""

    _platform_domain = "sensor"

    _attr_translation_key = "assigned_location"

    def __init__(self, coordinator: ChildScheduleCoordinator) -> None:
        super().__init__(coordinator, "assigned_location")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.result.assigned_location


class NextChangeSensor(ChildScheduleEntity, SensorEntity):
    """Next datetime at which the schedule changes."""

    _platform_domain = "sensor"

    _attr_translation_key = "next_change"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: ChildScheduleCoordinator) -> None:
        super().__init__(coordinator, "next_change")

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.data.next_change
