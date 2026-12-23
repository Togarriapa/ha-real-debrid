"""Whether the account is premium, and whether premium ends within a week."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .api import expiring_soon
from .entity import RealDebridEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([PremiumSensor(entry.runtime_data), PremiumExpiringSensor(entry.runtime_data)])


class PremiumSensor(RealDebridEntity, BinarySensorEntity):
    _attr_translation_key = "premium"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "premium")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["premium"]


class PremiumExpiringSensor(RealDebridEntity, BinarySensorEntity):
    _attr_translation_key = "premium_expiring_soon"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "premium_expiring_soon")

    @property
    def is_on(self) -> bool:
        return expiring_soon(self.coordinator.data)
