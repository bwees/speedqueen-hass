"""Polling coordinator for a single Speed Queen laundry room."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SpeedQueenAuthError, SpeedQueenClient, SpeedQueenError
from .const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_ORGANIZATION_ID,
    CONF_PHONE,
    CONF_ROOM_ID,
    DEFAULT_COUNTRY_CODE,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .models import RoomData

_LOGGER = logging.getLogger(__name__)

type SpeedQueenConfigEntry = ConfigEntry[SpeedQueenCoordinator]


class SpeedQueenCoordinator(DataUpdateCoordinator[RoomData]):
    """Keeps the machine list for one room up to date."""

    config_entry: SpeedQueenConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SpeedQueenConfigEntry) -> None:
        """Initialise the coordinator from a config entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_ROOM_ID]}",
            update_interval=UPDATE_INTERVAL,
        )
        self.room_id: str = entry.data[CONF_ROOM_ID]
        self.client = SpeedQueenClient(
            async_get_clientsession(hass),
            entry.data[CONF_DEVICE_ID],
            organization_id=entry.data.get(CONF_ORGANIZATION_ID),
        )

    async def _async_update_data(self) -> RoomData:
        """Fetch machines, logging back in once if the token has expired."""
        if self.client.token is None:
            await self._async_login()
        try:
            return await self._async_fetch()
        except SpeedQueenAuthError:
            await self._async_login()
            return await self._async_fetch()

    async def _async_fetch(self) -> RoomData:
        try:
            machines = await self.client.async_get_machines(self.room_id)
        except SpeedQueenAuthError:
            raise
        except SpeedQueenError as err:
            raise UpdateFailed(str(err)) from err
        return RoomData(machines=tuple(machines))

    async def _async_login(self) -> None:
        data = self.config_entry.data
        try:
            await self.client.async_login(
                data.get(CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE),
                data[CONF_PHONE],
                data[CONF_PASSWORD],
            )
        except SpeedQueenAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SpeedQueenError as err:
            raise UpdateFailed(str(err)) from err
