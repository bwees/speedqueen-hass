"""Live machine status stream for one Speed Queen laundry room."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import ClientError, ClientSession, WSMsgType, WSServerHandshakeError

from .api import SpeedQueenAuthError, SpeedQueenError

_LOGGER = logging.getLogger(__name__)

WS_URL = "wss://websocket.alliancelaundrydigital.com/"
WS_APP = "ca-ios"
WS_VERSION = "4.1.2"
WS_ORIGIN = "wss://websocket.alliancelaundrydigital.com"
HEARTBEAT_SECONDS = 30
INITIAL_BACKOFF_SECONDS = 5
MAX_BACKOFF_SECONDS = 300

EVENT_MACHINE_STATUS = "MACHINE_STATUS"
EVENT_SUBSCRIBE = "SUBSCRIBE"

type StatusCallback = Callable[[str, dict[str, Any]], None]
type TokenFactory = Callable[..., Awaitable[str]]


class SpeedQueenWebsocket:
    """Subscribes to a room topic and reports machine status as it changes."""

    def __init__(
        self,
        session: ClientSession,
        connection_id: str,
        room_id: str,
        token_factory: TokenFactory,
        on_status: StatusCallback,
        on_connected: Callable[[bool], None],
    ) -> None:
        """Initialise the stream for one room."""
        self._session = session
        self._connection_id = connection_id
        self._room_id = room_id
        self._token_factory = token_factory
        self._on_status = on_status
        self._on_connected = on_connected

    async def async_listen(self) -> None:
        """Stay subscribed to the room, reconnecting until cancelled."""
        backoff = INITIAL_BACKOFF_SECONDS
        renew_token = False
        while True:
            try:
                await self._async_connect(renew_token)
                backoff = INITIAL_BACKOFF_SECONDS
                renew_token = False
            except asyncio.CancelledError:
                raise
            except SpeedQueenAuthError as err:
                _LOGGER.debug("Speed Queen websocket rejected the token: %s", err)
                renew_token = True
            except SpeedQueenError as err:
                _LOGGER.debug("Speed Queen websocket disconnected: %s", err)
            finally:
                self._on_connected(False)

            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)

    async def _async_connect(self, renew_token: bool) -> None:
        """Hold one websocket connection open until it closes."""
        token = await self._token_factory(renew=renew_token)
        try:
            async with self._session.ws_connect(
                WS_URL,
                params={
                    "app": WS_APP,
                    "ver": WS_VERSION,
                    "connectionToken": self._connection_id,
                },
                headers={"Authorization": f"Bearer {token}", "Origin": WS_ORIGIN},
                heartbeat=HEARTBEAT_SECONDS,
            ) as websocket:
                await websocket.send_json(
                    {
                        "app": WS_APP,
                        "ver": WS_VERSION,
                        "eventType": EVENT_SUBSCRIBE,
                        "roomId": self._room_id,
                        "topics": [f"room:{self._room_id}"],
                    }
                )
                self._on_connected(True)
                _LOGGER.debug("Subscribed to Speed Queen room %s", self._room_id)

                async for message in websocket:
                    if message.type is not WSMsgType.TEXT:
                        break
                    self._handle_message(message.json())
        except WSServerHandshakeError as err:
            if err.status in (401, 403):
                raise SpeedQueenAuthError(
                    f"Websocket refused the token: {err}"
                ) from err
            raise SpeedQueenError(f"Websocket handshake failed: {err}") from err
        except ClientError as err:
            raise SpeedQueenError(f"Websocket connection failed: {err}") from err

    def _handle_message(self, message: dict[str, Any]) -> None:
        """Dispatch one decoded event."""
        if message.get("eventType") != EVENT_MACHINE_STATUS:
            return
        machine_id = message.get("machineId")
        status = message.get("data")
        if machine_id and isinstance(status, dict):
            self._on_status(str(machine_id), status)
