"""Config flow for the Speed Queen integration."""

from __future__ import annotations

import logging
import uuid
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import SpeedQueenAuthError, SpeedQueenClient, SpeedQueenError
from .const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_GEO_BOUNDARY_ID,
    CONF_ORGANIZATION_ID,
    CONF_PHONE,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    DEFAULT_COUNTRY_CODE,
    DOMAIN,
)
from .models import Credentials, Room, Session

_LOGGER = logging.getLogger(__name__)

CREDENTIALS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PHONE): TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEL)
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        vol.Optional(CONF_COUNTRY_CODE, default=DEFAULT_COUNTRY_CODE): str,
    }
)


class SpeedQueenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in, then pick the laundry room to track."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the flow state."""
        self._credentials: dict[str, Any] = {}
        self._session: Session | None = None
        self._rooms: list[Room] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the Speed Queen app credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._credentials = {
                CONF_PHONE: user_input[CONF_PHONE],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_COUNTRY_CODE: user_input.get(
                    CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE
                ),
                CONF_DEVICE_ID: str(uuid.uuid4()).upper(),
            }
            errors = await self._async_load_rooms()
            if not errors:
                return await self.async_step_room()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick which laundry room to create entities for."""
        assert self._session is not None

        if user_input is not None:
            room_id = user_input[CONF_ROOM_ID]
            room_name = next(
                (room.full_name for room in self._rooms if room.id == room_id), room_id
            )
            await self.async_set_unique_id(room_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=room_name,
                data={
                    **self._credentials,
                    CONF_ORGANIZATION_ID: self._session.organization_id,
                    CONF_GEO_BOUNDARY_ID: self._session.geo_boundary_id,
                    CONF_ROOM_ID: room_id,
                    CONF_ROOM_NAME: room_name,
                },
            )

        options = [
            SelectOptionDict(value=room.id, label=room.full_name)
            for room in self._rooms
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_ROOM_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                        custom_value=True,
                        sort=True,
                    )
                )
            }
        )
        return self.async_show_form(step_id="room", data_schema=schema)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start a re-authentication after the stored session was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for fresh credentials for an existing entry."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            self._credentials = {
                CONF_PHONE: user_input[CONF_PHONE],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_COUNTRY_CODE: user_input.get(
                    CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE
                ),
                CONF_DEVICE_ID: entry.data[CONF_DEVICE_ID],
            }
            errors = await self._async_load_rooms()
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates=self._credentials
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {**entry.data, **(user_input or {})}
            ),
            errors=errors,
        )

    async def _async_load_rooms(self) -> dict[str, str]:
        """Log in and fetch the room list, returning form errors on failure."""
        client = SpeedQueenClient(
            async_get_clientsession(self.hass), self._credentials[CONF_DEVICE_ID]
        )
        try:
            self._session = await client.async_login(
                Credentials(
                    country_code=self._credentials[CONF_COUNTRY_CODE],
                    phone=self._credentials[CONF_PHONE],
                    password=self._credentials[CONF_PASSWORD],
                )
            )
            self._rooms = await client.async_get_rooms(self._session.geo_boundary_id)
        except SpeedQueenAuthError:
            return {"base": "invalid_auth"}
        except SpeedQueenError as err:
            _LOGGER.debug("Speed Queen setup failed: %s", err)
            return {"base": "cannot_connect"}
        return {}
