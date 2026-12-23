"""Diagnostics with the token and anything that identifies the account or its files removed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import RealDebridConfigEntry
from .const import CONF_API_TOKEN

TO_REDACT = {CONF_API_TOKEN, "username", "title", "unique_id", "id", "email", "filename", "link", "uri"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: RealDebridConfigEntry) -> dict[str, Any]:
    data = dict(entry.runtime_data.data)
    data["events"] = [[kind, attrs] for kind, attrs in data.get("events", [])]  # tuples -> lists so they are redacted
    return {"entry": async_redact_data(entry.as_dict(), TO_REDACT), "data": async_redact_data(data, TO_REDACT)}
