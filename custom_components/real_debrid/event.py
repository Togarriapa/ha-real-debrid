"""Fires when a torrent finishes or fails."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .entity import RealDebridEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([TorrentEvent(entry.runtime_data)])


class TorrentEvent(RealDebridEntity, EventEntity):
    _attr_translation_key = "torrent"
    _attr_event_types = ["finished", "failed"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "torrent")
        self._last_data = coordinator.data

    @callback
    def _handle_coordinator_update(self) -> None:
        # Listeners also run after a failed refresh with the old data: fire each batch once.
        if self.coordinator.data is not self._last_data:
            self._last_data = self.coordinator.data
            for event_type, attrs in self.coordinator.data["events"]:
                self._trigger_event(event_type, attrs)
        super()._handle_coordinator_update()
