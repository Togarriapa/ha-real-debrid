"""Real-Debrid account in Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    ACTIVE,
    MAX_LISTED,
    MAX_LOOKUPS,
    ApiError,
    AuthError,
    RealDebridClient,
    expiring_soon,
    merge_torrents,
    missing_active,
    torrent_events,
    torrent_summary,
)
from .const import CONF_API_TOKEN, DOMAIN
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.EVENT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
POLL_IDLE = timedelta(minutes=15)
POLL_BUSY = timedelta(minutes=1)
POLL_SLOW = 3600  # seconds between traffic, hoster status and download-count refreshes
RETRY_SLOW = 600  # seconds before retrying slow data that came back empty
ISSUE_EXPIRING = "premium_expiring"


class RealDebridCoordinator(DataUpdateCoordinator[dict]):
    client: RealDebridClient


type RealDebridConfigEntry = ConfigEntry[RealDebridCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    client = RealDebridClient(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])

    seen: dict[str, str] | None = None  # torrent id -> status at the previous poll
    slow: dict = {}  # last good traffic / hosts / downloads values
    slow_due = 0.0  # time.monotonic() after which slow data is fetched again

    async def update() -> dict:
        nonlocal seen, slow, slow_due
        try:
            data = await client.fetch_data()
            active_list = data.pop("active_listing")
            recent = data.pop("recent_listing")
            data["events"], data["torrent_list"], data["recent_torrents"] = [], [], []
            if active_list is not None:
                current = merge_torrents(active_list, recent)
                for torrent_id in missing_active(seen, current)[:MAX_LOOKUPS]:
                    try:
                        found = await client.fetch_torrent(torrent_id)
                    except AuthError:
                        raise
                    except ApiError:  # keep its old status; looked up again next poll
                        found = {"id": torrent_id, "status": seen[torrent_id]}
                    if found:  # None: deleted, nothing to announce
                        current.append(found)
                data["events"] = torrent_events(seen, current)
                seen = {t["id"]: t["status"] for t in current}
                active = [t for t in active_list if t["status"] in ACTIVE]
                data["torrent_list"] = [torrent_summary(t) for t in active[:MAX_LISTED]]
                data["recent_torrents"] = [torrent_summary(t) for t in recent[:MAX_LISTED]]
                coordinator.update_interval = POLL_BUSY if active else POLL_IDLE
            if time.monotonic() >= slow_due:
                fresh = await client.fetch_slow(dt_util.now().date())
                # A request that failed keeps its last good value.
                slow = {**slow, **{k: v for k, v in fresh.items() if v is not None}}
                slow_due = time.monotonic() + (POLL_SLOW if None not in fresh.values() else RETRY_SLOW)
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:  # includes HTTP 429; the next interval retries
            raise UpdateFailed(str(err)) from err
        for key in ("traffic", "traffic_today", "hosts_down", "downloads_today"):
            data[key] = slow.get(key)
        _sync_issue(hass, entry, data)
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


def _sync_issue(hass: HomeAssistant, entry: RealDebridConfigEntry, data: dict) -> None:
    """Repairs issue while premium has less than a week left; removed once renewed."""
    issue_id = f"{ISSUE_EXPIRING}_{entry.entry_id}"
    if expiring_soon(data):
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_EXPIRING,
            translation_placeholders={
                "username": data["username"],
                "days": str(round(data["premium_seconds"] / 86400, 1)),
                "url": "https://real-debrid.com/premium",
            },
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_unload_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: RealDebridConfigEntry) -> None:
    ir.async_delete_issue(hass, DOMAIN, f"{ISSUE_EXPIRING}_{entry.entry_id}")
