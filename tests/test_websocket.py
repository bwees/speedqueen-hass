"""Tests for the Speed Queen websocket stream."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any

import pytest
from aiohttp import WSMsgType, web

from custom_components.speedqueen import websocket as websocket_module
from custom_components.speedqueen.api import SpeedQueenAuthError
from custom_components.speedqueen.websocket import SpeedQueenWebsocket
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession


async def wait_until(predicate, timeout: float = 5.0) -> None:
    """Wait for a predicate to hold, failing the test if it never does."""
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


class FakeServer:
    """A stand-in for the Speed Queen websocket endpoint."""

    def __init__(self, events: list[dict[str, Any]], status: int | None = None) -> None:
        """Replay the given events at each client that subscribes."""
        self.events = events
        self.status = status
        self.subscriptions: list[dict[str, Any]] = []
        self.authorizations: list[str | None] = []
        self.connections = 0

    async def handler(self, request: web.Request) -> web.WebSocketResponse:
        """Serve one websocket connection, then hang up."""
        self.connections += 1
        self.authorizations.append(request.headers.get("Authorization"))
        if self.status == 401:
            raise web.HTTPUnauthorized
        if self.status is not None:
            raise web.HTTPBadGateway

        websocket = web.WebSocketResponse()
        await websocket.prepare(request)
        async for message in websocket:
            if message.type is not WSMsgType.TEXT:
                break
            self.subscriptions.append(message.json())
            for event in self.events:
                await websocket.send_json(event)
            break
        await websocket.close()
        return websocket


@pytest.fixture(name="stream")
def stream_fixture(
    hass: HomeAssistant, socket_enabled, aiohttp_server, monkeypatch, request
):
    """Run the stream against a local websocket server."""

    async def _start(
        server: FakeServer, token_factory: object = None
    ) -> tuple[list[tuple[str, dict[str, Any]]], list[bool]]:
        app = web.Application()
        app.router.add_get("/", server.handler)
        test_server = await aiohttp_server(app)
        monkeypatch.setattr(websocket_module, "WS_URL", str(test_server.make_url("/")))
        monkeypatch.setattr(websocket_module, "INITIAL_BACKOFF_SECONDS", 0)

        async def _default_token(*, renew: bool = False) -> str:
            return "renewed-token" if renew else "a-token"

        statuses: list[tuple[str, dict[str, Any]]] = []
        connected: list[bool] = []
        listener = SpeedQueenWebsocket(
            async_get_clientsession(hass),
            "connection-id",
            "8173",
            token_factory or _default_token,
            lambda machine_id, status: statuses.append((machine_id, status)),
            connected.append,
        )
        task = asyncio.create_task(listener.async_listen())

        async def _stop() -> None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        request.addfinalizer(lambda: hass.loop.create_task(_stop()))
        return statuses, connected

    return _start


async def test_subscribes_to_the_room(stream, websocket_events) -> None:
    server = FakeServer(websocket_events[:1])

    _, connected = await stream(server)
    await wait_until(lambda: server.subscriptions)

    assert server.subscriptions[0] == {
        "app": "ca-ios",
        "ver": "4.1.2",
        "eventType": "SUBSCRIBE",
        "roomId": "8173",
        "topics": ["room:8173"],
    }
    assert server.authorizations[0] == "Bearer a-token"
    assert connected[0] is True


async def test_machine_status_events_are_dispatched(stream, websocket_events) -> None:
    server = FakeServer(websocket_events)

    statuses, _ = await stream(server)
    await wait_until(lambda: len(statuses) >= len(websocket_events))

    machine_id, status = statuses[0]
    assert machine_id == "1556163"
    assert status["statusId"] == "NETWORK_ERROR"
    assert status["remainingSeconds"] == 3600
    assert statuses[7][0] == "1556155"
    assert statuses[7][1]["statusId"] == "AVAILABLE"


async def test_events_without_a_machine_status_are_ignored(stream) -> None:
    server = FakeServer(
        [
            {"eventType": "SOMETHING_ELSE", "machineId": "1556163", "data": {}},
            {"eventType": "MACHINE_STATUS", "machineId": "1556163"},
            {"eventType": "MACHINE_STATUS", "data": {"statusId": "IN_USE"}},
        ]
    )

    statuses, _ = await stream(server)
    await wait_until(lambda: server.connections >= 2)

    assert statuses == []


async def test_reconnects_after_the_server_hangs_up(stream, websocket_events) -> None:
    server = FakeServer(websocket_events[:1])

    statuses, connected = await stream(server)
    await wait_until(lambda: len(statuses) >= 3)

    assert server.connections >= 3
    assert connected[:3] == [True, False, True]


async def test_rejected_token_is_renewed_on_the_next_attempt(stream) -> None:
    server = FakeServer([], status=401)
    renewals: list[bool] = []

    async def _token(*, renew: bool = False) -> str:
        renewals.append(renew)
        return "a-token"

    await stream(server, _token)
    await wait_until(lambda: len(renewals) >= 2)

    assert renewals[0] is False
    assert renewals[1] is True


async def test_login_failure_keeps_the_stream_retrying(stream) -> None:
    server = FakeServer([], status=401)
    attempts: list[bool] = []

    async def _token(*, renew: bool = False) -> str:
        attempts.append(renew)
        raise SpeedQueenAuthError("credentials rejected")

    await stream(server, _token)
    await wait_until(lambda: len(attempts) >= 3)

    assert server.connections == 0
