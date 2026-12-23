"""Set up Real-Debrid with the private API token."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import ApiError, AuthError, RealDebridClient
from .const import CONF_API_TOKEN, DOMAIN

SCHEMA = vol.Schema(
    {vol.Required(CONF_API_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
)


class RealDebridConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _check(self, token: str) -> tuple[str | None, dict]:
        """Return (error key or None, the user)."""
        client = RealDebridClient(async_get_clientsession(self.hass), token)
        try:
            return None, await client.fetch_user()
        except AuthError:
            return "invalid_auth", {}
        except ApiError:
            return "cannot_connect", {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error, user = await self._check(user_input[CONF_API_TOKEN])
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user["username"], data={CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip()}
                )
        return self.async_show_form(
            step_id="user", data_schema=SCHEMA, errors=errors,
            description_placeholders={"url": "https://real-debrid.com/apitoken"},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error, user = await self._check(user_input[CONF_API_TOKEN])
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data={CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip()}
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=SCHEMA, errors=errors,
            description_placeholders={"url": "https://real-debrid.com/apitoken"},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error, user = await self._check(user_input[CONF_API_TOKEN])
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), data={CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip()}
                )
        return self.async_show_form(
            step_id="reconfigure", data_schema=SCHEMA, errors=errors,
            description_placeholders={"url": "https://real-debrid.com/apitoken"},
        )
