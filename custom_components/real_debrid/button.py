"""Convert fidelity points into premium days."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .api import ApiError
from .entity import RealDebridEntity

MIN_POINTS = 1000  # 1000 points = 30 days of premium, per the website


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ConvertPointsButton(entry.runtime_data)])


class ConvertPointsButton(RealDebridEntity, ButtonEntity):
    _attr_translation_key = "convert_points"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "convert_points")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data["points"] >= MIN_POINTS

    async def async_press(self) -> None:
        try:
            await self.coordinator.client.convert_points()
        except ApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
