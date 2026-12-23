"""Premium expiry, days left, points, torrents, traffic, hosters and downloads."""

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
from homeassistant.const import UnitOfInformation, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import RealDebridConfigEntry
from .entity import RealDebridEntity


@dataclass(frozen=True, kw_only=True)
class RealDebridSensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]
    attrs: Callable[[dict], dict] | None = None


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
        attrs=lambda d: {
            "limit": d["torrents_limit"], "torrents": d["torrent_list"], "recent": d["recent_torrents"],
        },
    ),
    RealDebridSensorDescription(
        key="traffic_used_today",
        translation_key="traffic_used_today",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,  # resets each day
        value=lambda d: d["traffic_today"],
    ),
    RealDebridSensorDescription(
        key="hosters_down",
        translation_key="hosters_down",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: None if d["hosts_down"] is None else len(d["hosts_down"]),
        attrs=lambda d: {"hosts": d["hosts_down"]},
    ),
    RealDebridSensorDescription(
        key="downloads_today",
        translation_key="downloads_today",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: d["downloads_today"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: RealDebridConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(RealDebridSensor(coordinator, desc) for desc in SENSORS)

    known: set[str] = set()

    @callback
    def add_traffic_sensors() -> None:
        """One sensor per limited hoster, only when the API returns any (new ones appear later)."""
        new = set(coordinator.data.get("traffic") or {}) - known
        known.update(new)
        async_add_entities(TrafficLeftSensor(coordinator, host) for host in sorted(new))

    add_traffic_sensors()
    entry.async_on_unload(coordinator.async_add_listener(add_traffic_sensors))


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
        attrs = self.entity_description.attrs
        return attrs(self.coordinator.data) if attrs else None


class TrafficLeftSensor(RealDebridEntity, SensorEntity):
    """Traffic left on one limited hoster; the unit depends on the hoster's `type` attribute."""

    _attr_translation_key = "traffic_left"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, host: str) -> None:
        super().__init__(coordinator, f"traffic_left_{host}")
        self._host = host
        self._attr_translation_placeholders = {"host": host}

    @property
    def _entry(self) -> dict | None:
        return (self.coordinator.data.get("traffic") or {}).get(self._host)

    @property
    def available(self) -> bool:
        return super().available and self._entry is not None

    @property
    def native_value(self) -> Any:
        return self._entry["left"] if self._entry else None

    @property
    def _is_bytes(self) -> bool:
        # Real-Debrid gives "left" in bytes for gigabyte/byte limits and as a count for "links".
        return bool(self._entry) and self._entry.get("type") in ("gigabytes", "bytes")

    @property
    def device_class(self) -> SensorDeviceClass | None:
        return SensorDeviceClass.DATA_SIZE if self._is_bytes else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self._is_bytes:
            return UnitOfInformation.BYTES
        return "links" if self._entry and self._entry.get("type") == "links" else None

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        return UnitOfInformation.GIGABYTES if self._is_bytes else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return {k: v for k, v in self._entry.items() if k != "left"} if self._entry else None
