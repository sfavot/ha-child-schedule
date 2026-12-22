"""Services for the Child Schedule integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_CHILD_ID,
    ATTR_CLEAR_POSITION,
    ATTR_END,
    ATTR_EXCEPTION_ID,
    ATTR_LATITUDE,
    ATTR_LOCATION,
    ATTR_LONGITUDE,
    ATTR_REASON,
    ATTR_START,
    DOMAIN,
    SERVICE_ADD_EXCEPTION,
    SERVICE_CANCEL_NEXT_PERIOD,
    SERVICE_CLEAR_OVERRIDE,
    SERVICE_REMOVE_EXCEPTION,
    SERVICE_SET_OVERRIDE,
    SERVICE_UPDATE_EXCEPTION,
)
from .coordinator import ChildScheduleCoordinator
from .options_flow.selectors import ha_datetime
from .rules import (
    ExceptionPeriodError,
    ManualOverride,
    ScheduleException,
    UnknownExceptionError,
)

SET_OVERRIDE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHILD_ID): cv.string,
        vol.Required(ATTR_LOCATION): cv.string,
        vol.Optional(ATTR_START): ha_datetime,
        vol.Optional(ATTR_END): ha_datetime,
        vol.Optional(ATTR_REASON): cv.string,
    }
)

CLEAR_OVERRIDE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHILD_ID): cv.string,
    }
)

ADD_EXCEPTION_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHILD_ID): cv.string,
        vol.Required(ATTR_LOCATION): cv.string,
        vol.Required(ATTR_START): ha_datetime,
        vol.Required(ATTR_END): ha_datetime,
        vol.Optional(ATTR_REASON): cv.string,
        vol.Inclusive(ATTR_LATITUDE, "position"): cv.latitude,
        vol.Inclusive(ATTR_LONGITUDE, "position"): cv.longitude,
    }
)

def _new_position_or_clear(data: dict[str, Any]) -> dict[str, Any]:
    """Refuse a new point together with ``clear_position: true``.

    ``clear_position`` defaults to false, so a key count would always see it.
    """
    if data[ATTR_CLEAR_POSITION] and ATTR_LATITUDE in data:
        raise vol.Invalid("clear_position cannot be combined with latitude/longitude")
    return data


UPDATE_EXCEPTION_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required(ATTR_CHILD_ID): cv.string,
            vol.Required(ATTR_EXCEPTION_ID): cv.string,
            vol.Optional(ATTR_LOCATION): cv.string,
            vol.Optional(ATTR_START): ha_datetime,
            vol.Optional(ATTR_END): ha_datetime,
            vol.Optional(ATTR_REASON): cv.string,
            vol.Inclusive(ATTR_LATITUDE, "position"): cv.latitude,
            vol.Inclusive(ATTR_LONGITUDE, "position"): cv.longitude,
            vol.Optional(ATTR_CLEAR_POSITION, default=False): cv.boolean,
        }
    ),
    _new_position_or_clear,
)

REMOVE_EXCEPTION_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHILD_ID): cv.string,
        vol.Required(ATTR_EXCEPTION_ID): cv.string,
    }
)

CANCEL_NEXT_PERIOD_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHILD_ID): cv.string,
    }
)


def _find_coordinator(hass: HomeAssistant, child_id: str) -> ChildScheduleCoordinator:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        coordinator: ChildScheduleCoordinator = entry.runtime_data
        if coordinator.child_id == child_id:
            return coordinator
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_child",
        translation_placeholders={"child_id": child_id},
    )


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration services (idempotent)."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_OVERRIDE):
        return

    async def handle_set_override(call: ServiceCall) -> None:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        await coordinator.async_set_override(
            ManualOverride(
                location=call.data[ATTR_LOCATION],
                start=call.data.get(ATTR_START, dt_util.now()),
                end=call.data.get(ATTR_END),
                reason=call.data.get(ATTR_REASON),
            )
        )

    async def handle_clear_override(call: ServiceCall) -> None:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        await coordinator.async_clear_override()

    async def handle_add_exception(call: ServiceCall) -> None:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        await coordinator.async_add_exception(
            ScheduleException(
                location=call.data[ATTR_LOCATION],
                start=call.data[ATTR_START],
                end=call.data[ATTR_END],
                reason=call.data.get(ATTR_REASON),
                latitude=call.data.get(ATTR_LATITUDE),
                longitude=call.data.get(ATTR_LONGITUDE),
            )
        )

    async def handle_update_exception(call: ServiceCall) -> None:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        exception_id = call.data[ATTR_EXCEPTION_ID]
        changes = {
            key: call.data[key]
            for key in (
                ATTR_LOCATION,
                ATTR_START,
                ATTR_END,
                ATTR_REASON,
                ATTR_LATITUDE,
                ATTR_LONGITUDE,
            )
            if key in call.data
        }
        try:
            await coordinator.async_update_exception(
                exception_id,
                clear_position=call.data[ATTR_CLEAR_POSITION],
                **changes,
            )
        except UnknownExceptionError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_exception",
                translation_placeholders={"exception_id": exception_id},
            ) from err
        except ExceptionPeriodError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_exception_period",
            ) from err

    async def handle_remove_exception(call: ServiceCall) -> None:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        await coordinator.async_remove_exceptions({call.data[ATTR_EXCEPTION_ID]})

    async def handle_cancel_next_period(call: ServiceCall) -> dict[str, Any]:
        coordinator = _find_coordinator(hass, call.data[ATTR_CHILD_ID])
        exception = await coordinator.async_cancel_next_period()
        return {
            ATTR_EXCEPTION_ID: exception.id,
            ATTR_LOCATION: exception.location,
            ATTR_START: exception.start.isoformat(),
            ATTR_END: exception.end.isoformat(),
        }

    hass.services.async_register(
        DOMAIN, SERVICE_SET_OVERRIDE, handle_set_override, schema=SET_OVERRIDE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_OVERRIDE,
        handle_clear_override,
        schema=CLEAR_OVERRIDE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_EXCEPTION, handle_add_exception, schema=ADD_EXCEPTION_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_EXCEPTION,
        handle_update_exception,
        schema=UPDATE_EXCEPTION_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REMOVE_EXCEPTION,
        handle_remove_exception,
        schema=REMOVE_EXCEPTION_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_NEXT_PERIOD,
        handle_cancel_next_period,
        schema=CANCEL_NEXT_PERIOD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
