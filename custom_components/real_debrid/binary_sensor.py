"""Whether the account is premium."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .entity import RealDebridEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([PremiumSensor(entry.runtime_data)])


class PremiumSensor(RealDebridEntity, BinarySensorEntity):
    _attr_translation_key = "premium"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "premium")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["premium"]
