"""Real-Debrid account in Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, AuthError, RealDebridClient
from .const import CONF_API_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]


class RealDebridCoordinator(DataUpdateCoordinator[dict]):
    client: RealDebridClient


type RealDebridConfigEntry = ConfigEntry[RealDebridCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    client = RealDebridClient(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])

    async def update() -> dict:
        try:
            return await client.fetch_data()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err

    coordinator = RealDebridCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_method=update,
        update_interval=timedelta(minutes=15),
    )
    coordinator.client = client
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
