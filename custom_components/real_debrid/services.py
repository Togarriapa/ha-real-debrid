"""Services: add a magnet link and unrestrict a hoster link."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv

from .api import ApiError
from .const import DOMAIN

CONF_ENTRY = "config_entry_id"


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
    async def add_magnet(call: ServiceCall) -> dict:
        coordinator = _coordinator(hass, call)
        try:
            result = await coordinator.client.add_magnet(call.data["magnet"], call.data["select_all"])
        except ApiError as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()
        return result

    async def unrestrict_link(call: ServiceCall) -> dict:
        try:
            return await _coordinator(hass, call).client.unrestrict_link(call.data["link"])
        except ApiError as err:
            raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN, "add_magnet", add_magnet,
        schema=vol.Schema({
            vol.Required("magnet"): cv.string,
            vol.Optional("select_all", default=True): cv.boolean,
            vol.Optional(CONF_ENTRY): cv.string,
        }),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, "unrestrict_link", unrestrict_link,
        schema=vol.Schema({vol.Required("link"): cv.string, vol.Optional(CONF_ENTRY): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
