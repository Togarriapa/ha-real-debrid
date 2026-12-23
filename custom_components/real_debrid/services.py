"""Services: torrents, links and downloads. Deleting is always an explicit call."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv

from .api import ApiError
from .const import DOMAIN

CONF_ENTRY = "config_entry_id"
ITEM_ID = vol.All(cv.string, vol.Match(r"^[A-Za-z0-9_-]+$"))
FILE_IDS = vol.Any(
    vol.All(cv.string, vol.Lower, vol.Equal("all")),
    vol.All(cv.ensure_list, [vol.All(vol.Coerce(int), vol.Range(min=1))]),
)


def _coordinator(hass: HomeAssistant, call: ServiceCall):
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    if entry_id := call.data.get(CONF_ENTRY):
        entries = [e for e in entries if e.entry_id == entry_id]
    if len(entries) != 1:
        raise ServiceValidationError(
            "No loaded Real-Debrid account matches" if not entries
            else "More than one Real-Debrid account is set up; pass config_entry_id"
        )
    return entries[0].runtime_data


def async_register_services(hass: HomeAssistant) -> None:
    def api_call(method: str, *fields: str):
        """A service that calls client.<method>(*call.data[field]) and returns its result."""
        async def handler(call: ServiceCall):
            coordinator = _coordinator(hass, call)
            try:
                result = await getattr(coordinator.client, method)(*(call.data[f] for f in fields))
            except ApiError as err:
                raise HomeAssistantError(str(err)) from err
            return result, coordinator
        return handler

    async def add_magnet(call: ServiceCall) -> dict:
        coordinator = _coordinator(hass, call)
        try:
            result = await coordinator.client.add_magnet(call.data["magnet"], call.data["select_all"])
        except ApiError as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()
        return result

    def with_refresh(method: str, *fields: str):
        inner = api_call(method, *fields)

        async def handler(call: ServiceCall) -> None:
            _, coordinator = await inner(call)
            await coordinator.async_request_refresh()
        return handler

    def with_response(method: str, key: str | None, *fields: str):
        inner = api_call(method, *fields)

        async def handler(call: ServiceCall) -> dict:
            result, _ = await inner(call)
            return {key: result} if key else result
        return handler

    def schema(fields: dict) -> vol.Schema:
        return vol.Schema({**fields, vol.Optional(CONF_ENTRY): cv.string})

    hass.services.async_register(
        DOMAIN, "add_magnet", add_magnet,
        schema=schema({vol.Required("magnet"): cv.string, vol.Optional("select_all", default=True): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, "unrestrict_link", with_response("unrestrict_link", None, "link"),
        schema=schema({vol.Required("link"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, "check_link", with_response("check_link", None, "link"),
        schema=schema({vol.Required("link"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, "unrestrict_folder", with_response("unrestrict_folder", "links", "link"),
        schema=schema({vol.Required("link"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, "select_files", with_refresh("select_files", "torrent_id", "file_ids"),
        schema=schema({vol.Required("torrent_id"): ITEM_ID, vol.Optional("file_ids", default="all"): FILE_IDS}),
    )
    hass.services.async_register(
        DOMAIN, "delete_torrent", with_refresh("delete_torrent", "torrent_id"),
        schema=schema({vol.Required("torrent_id"): ITEM_ID}),
    )
    hass.services.async_register(
        DOMAIN, "delete_download", with_refresh("delete_download", "download_id"),
        schema=schema({vol.Required("download_id"): ITEM_ID}),
    )
