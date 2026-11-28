"""Button entities for the Child Schedule integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..coordinator import ChildScheduleConfigEntry, ChildScheduleCoordinator
from ..entity import ChildScheduleEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChildScheduleConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button platform."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            CancelNextPeriodButton(coordinator),
            RestoreScheduleButton(coordinator),
        ]
    )


class CancelNextPeriodButton(ChildScheduleEntity, ButtonEntity):
    """Put the default location back on the next period away from it."""

    _platform_domain = "button"

    _attr_translation_key = "cancel_next_period"

    def __init__(self, coordinator: ChildScheduleCoordinator) -> None:
        super().__init__(coordinator, "cancel_next_period")

    async def async_press(self) -> None:
        await self.coordinator.async_cancel_next_period()


class RestoreScheduleButton(ChildScheduleEntity, ButtonEntity):
    """Remove the cancellations made with the cancel button."""

    _platform_domain = "button"

    _attr_translation_key = "restore_schedule"

    def __init__(self, coordinator: ChildScheduleCoordinator) -> None:
        super().__init__(coordinator, "restore_schedule")

    async def async_press(self) -> None:
        await self.coordinator.async_restore_schedule()
