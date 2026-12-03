"""Coordinator for a single Speed Queen laundry room.

The machine roster comes from the REST API because the websocket only carries
status payloads, with no machine name or washer/dryer flag. Statuses then
arrive as pushed events; the roster is refreshed occasionally so that machines
added to or removed from the room are picked up.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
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
    ROSTER_INTERVAL,
)
from .models import Credentials, RoomData
from .websocket import SpeedQueenWebsocket

_LOGGER = logging.getLogger(__name__)

type SpeedQueenConfigEntry = ConfigEntry[SpeedQueenCoordinator]


class SpeedQueenCoordinator(DataUpdateCoordinator[RoomData]):
    """Holds the machine roster and applies pushed status updates to it."""

    config_entry: SpeedQueenConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SpeedQueenConfigEntry) -> None:
        """Initialise the coordinator from a config entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_ROOM_ID]}",
            update_interval=None,
        )
        self.room_id: str = entry.data[CONF_ROOM_ID]
        self.room_device_id: str | None = None
        self.connected = False
        self.client = SpeedQueenClient(
            async_get_clientsession(hass),
            entry.data[CONF_DEVICE_ID],
            credentials=Credentials(
                country_code=entry.data.get(CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE),
                phone=entry.data[CONF_PHONE],
                password=entry.data[CONF_PASSWORD],
            ),
            organization_id=entry.data.get(CONF_ORGANIZATION_ID),
        )
        self._websocket = SpeedQueenWebsocket(
            async_get_clientsession(hass),
            entry.data[CONF_DEVICE_ID],
            self.room_id,
            self.client.async_token,
            self._handle_status,
            self._handle_connected,
        )

    async def async_start(self) -> None:
        """Load the roster, then follow the room over the websocket."""
        await self.async_config_entry_first_refresh()
        self.config_entry.async_create_background_task(
            self.hass,
            self._websocket.async_listen(),
            f"{DOMAIN} websocket {self.room_id}",
        )
        self.config_entry.async_on_unload(
            async_track_time_interval(
                self.hass, self._async_refresh_roster, ROSTER_INTERVAL
            )
        )

    async def _async_update_data(self) -> RoomData:
        """Fetch the machine roster, logging in again if the token has expired."""
        await self._async_token()
        try:
            return await self._async_fetch()
        except SpeedQueenAuthError:
            await self._async_token(renew=True)
        try:
            return await self._async_fetch()
        except SpeedQueenAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err

    async def _async_fetch(self) -> RoomData:
        try:
            machines = await self.client.async_get_machines(self.room_id)
        except SpeedQueenAuthError:
            raise
        except SpeedQueenError as err:
            raise UpdateFailed(str(err)) from err
        return RoomData(machines=tuple(machines))

    async def _async_refresh_roster(self, _now: datetime) -> None:
        """Pick up machines added to or removed from the room."""
        await self.async_refresh()

    async def _async_token(self, *, renew: bool = False) -> None:
        """Make sure a session token is available for the REST roster."""
        try:
            await self.client.async_token(renew=renew)
        except SpeedQueenAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SpeedQueenError as err:
            raise UpdateFailed(str(err)) from err

    @callback
    def _handle_status(self, machine_id: str, status: dict[str, Any]) -> None:
        """Apply one pushed machine status to the roster."""
        if self.data is None:
            return
        updated = self.data.with_machine_status(machine_id, status)
        if updated is not self.data:
            self.async_set_updated_data(updated)

    @callback
    def _handle_connected(self, connected: bool) -> None:
        """Track whether the room is currently being streamed."""
        if connected != self.connected:
            self.connected = connected
            self.async_update_listeners()
