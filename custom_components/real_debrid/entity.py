"""Shared base: one HA device per Real-Debrid account."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class RealDebridEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator)
        user_id = coordinator.data["id"]
        self._attr_unique_id = f"{user_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(user_id))},
            name=f"Real-Debrid {coordinator.data['username']}",
            manufacturer="Real-Debrid",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://real-debrid.com/account",
        )
