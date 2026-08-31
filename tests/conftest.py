"""Shared fixtures for the Speed Queen tests."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speedqueen import coordinator as coordinator_module
from custom_components.speedqueen.api import AUTH_TOKEN_HEADER
from custom_components.speedqueen.const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_ORGANIZATION_ID,
    CONF_PHONE,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    DOMAIN,
)
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant

MACHINES_URL = "https://api.alliancelslabs.com/rooms/8173/machines"
LOGIN_URL = "https://api.alliancelslabs.com/auth/login"

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Load a captured API response."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Make the custom component loadable in every test."""
    yield


@pytest.fixture(name="machines_payload")
def machines_payload_fixture() -> list[dict[str, Any]]:
    """Return a real /rooms/{id}/machines response."""
    return load_fixture("machines.json")


@pytest.fixture(name="geo_boundaries_payload")
def geo_boundaries_payload_fixture() -> dict[str, Any]:
    """Return a trimmed /geoBoundaries/{id} response."""
    return load_fixture("geo_boundaries.json")


@pytest.fixture(name="login_payload")
def login_payload_fixture() -> dict[str, Any]:
    """Return a minimal /auth/login response."""
    return {
        "id": "user-guid",
        "userGuid": "user-guid",
        "organization": {"id": "1162106"},
        "accounts": [{"geoBoundary": {"id": "8455"}}],
    }


@pytest.fixture(name="websocket_events")
def websocket_events_fixture() -> list[dict[str, Any]]:
    """Return the MACHINE_STATUS events captured from a room subscription."""
    return load_fixture("websocket_events.json")


class StubStream:
    """Stands in for the websocket so tests can drive pushed events."""

    def __init__(
        self, session, connection_id, room_id, token_factory, on_status, on_connected
    ) -> None:
        """Record the wiring the coordinator handed to the websocket."""
        self.room_id = room_id
        self.token_factory = token_factory
        self.push = on_status
        self.set_connected = on_connected

    async def async_listen(self) -> None:
        """Idle until the config entry is unloaded."""
        await asyncio.Event().wait()


@pytest.fixture(name="stub_stream")
def stub_stream_fixture(monkeypatch) -> list[StubStream]:
    """Replace the websocket with a stub tests can push events through."""
    created: list[StubStream] = []

    def _create(*args: object) -> StubStream:
        created.append(StubStream(*args))
        return created[-1]

    monkeypatch.setattr(coordinator_module, "SpeedQueenWebsocket", _create)
    return created


@pytest.fixture(name="entry")
def entry_fixture(hass: HomeAssistant, stub_stream) -> MockConfigEntry:
    """Return a configured Haas Hall laundry room."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="8173",
        title="Haas Hall",
        data={
            CONF_PHONE: "4124204723",
            CONF_PASSWORD: "hunter2",
            CONF_COUNTRY_CODE: "1",
            CONF_DEVICE_ID: "device-id",
            CONF_ORGANIZATION_ID: "1162106",
            CONF_ROOM_ID: "8173",
            CONF_ROOM_NAME: "Haas Hall",
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture(name="api")
def api_fixture(aioclient_mock, login_payload, machines_payload):
    """Mock the login and machine roster requests."""
    aioclient_mock.post(
        LOGIN_URL, json=login_payload, headers={AUTH_TOKEN_HEADER: "a-token"}
    )
    aioclient_mock.get(MACHINES_URL, json=machines_payload)
    return aioclient_mock


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration and wait for entities to be added."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
