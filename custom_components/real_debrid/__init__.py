"""Real-Debrid account in Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ACTIVE, MAX_LISTED, ApiError, AuthError, RealDebridClient, torrent_events, torrent_summary
from .const import CONF_API_TOKEN, DOMAIN
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.EVENT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
POLL_IDLE = timedelta(minutes=15)
POLL_BUSY = timedelta(minutes=1)


class RealDebridCoordinator(DataUpdateCoordinator[dict]):
    client: RealDebridClient


type RealDebridConfigEntry = ConfigEntry[RealDebridCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    client = RealDebridClient(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])

    seen: dict[str, str] | None = None  # torrent id -> status at the previous poll

    async def update() -> dict:
        nonlocal seen
        try:
            data = await client.fetch_data()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:  # includes HTTP 429; the next interval retries
            raise UpdateFailed(str(err)) from err
        torrents = data.pop("all_torrents")
        data["events"], data["torrent_list"] = [], []
        if torrents is not None:
            data["events"] = torrent_events(seen, torrents)
            seen = {t["id"]: t["status"] for t in torrents}
            active = [t for t in torrents if t["status"] in ACTIVE]
            data["torrent_list"] = [torrent_summary(t) for t in active[:MAX_LISTED]]
            coordinator.update_interval = POLL_BUSY if active else POLL_IDLE
        return data

    coordinator = RealDebridCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_method=update,
        update_interval=POLL_IDLE,
    )
    coordinator.client = client
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
