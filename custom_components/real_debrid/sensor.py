"""Premium expiry, days left, fidelity points and active torrents."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .entity import RealDebridEntity


@dataclass(frozen=True, kw_only=True)
class RealDebridSensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]


SENSORS = (
    RealDebridSensorDescription(
        key="premium_expiration",
        translation_key="premium_expiration",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda d: d["expiration"],
    ),
    RealDebridSensorDescription(
        key="premium_days_left",
        translation_key="premium_days_left",
        native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=1,
        value=lambda d: round(d["premium_seconds"] / 86400, 1),
    ),
    RealDebridSensorDescription(
        key="fidelity_points",
        translation_key="fidelity_points",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: d["points"],
    ),
    RealDebridSensorDescription(
        key="active_torrents",
        translation_key="active_torrents",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: d["torrents"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(RealDebridSensor(entry.runtime_data, desc) for desc in SENSORS)


class RealDebridSensor(RealDebridEntity, SensorEntity):
    entity_description: RealDebridSensorDescription

    def __init__(self, coordinator, description: RealDebridSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key == "active_torrents":
            return {
                "limit": self.coordinator.data["torrents_limit"],
                "torrents": self.coordinator.data["torrent_list"],
            }
        return None
