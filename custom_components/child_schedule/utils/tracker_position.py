"""Position reported by the schedule device tracker."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .location_labels import display_location

LATITUDE_KEY = "latitude"
LONGITUDE_KEY = "longitude"


@dataclass(frozen=True, slots=True)
class TrackerPosition:
    """Coordinates and state label of the tracker."""

    latitude: float
    longitude: float
    location_name: str


def position_from_metadata(
    metadata: Mapping[str, Any] | None,
    location: str,
    labels: Mapping[str, str] | None = None,
) -> TrackerPosition | None:
    """Return the position carried by a schedule result, if any.

    The point comes from the exception that applies; the state is the display
    label of the effective location (e.g. "Grandparents"), not a zone.
    """
    if not metadata:
        return None
    latitude = metadata.get(LATITUDE_KEY)
    longitude = metadata.get(LONGITUDE_KEY)
    if latitude is None or longitude is None:
        return None
    return TrackerPosition(
        latitude=float(latitude),
        longitude=float(longitude),
        location_name=display_location(location, labels),
    )
