"""Tests for the Speed Queen sensors."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.speedqueen.api import AUTH_TOKEN_HEADER
from custom_components.speedqueen.const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_ORGANIZATION_ID,
    CONF_PHONE,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    DOMAIN,
    UPDATE_INTERVAL,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

MACHINES_URL = "https://api.alliancelslabs.com/rooms/8173/machines"


@pytest.fixture(name="entry")
def entry_fixture(hass: HomeAssistant) -> MockConfigEntry:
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
    """Mock login plus the machine list."""
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "a-token"},
    )
    aioclient_mock.get(MACHINES_URL, json=machines_payload)
    return aioclient_mock


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration and wait for entities to be added."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_creates_entities_for_every_machine(
    hass: HomeAssistant, entry, api
) -> None:
    await setup_entry(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    entities = [
        state.entity_id
        for state in hass.states.async_all("sensor")
        if state.entity_id.startswith(("sensor.washer_", "sensor.dryer_"))
    ]
    assert len(entities) == 22


async def test_room_statistics(hass: HomeAssistant, entry, api) -> None:
    await setup_entry(hass, entry)

    washers = hass.states.get("sensor.haas_hall_washers_available")
    assert washers.state == "1"
    assert washers.attributes["total"] == 5

    dryers = hass.states.get("sensor.haas_hall_dryers_available")
    assert dryers.state == "0"
    assert dryers.attributes["total"] == 6

    assert hass.states.get("sensor.haas_hall_next_washer_available_in").state == "0"
    assert hass.states.get("sensor.haas_hall_next_dryer_available_in").state == "12"


async def test_machine_status_and_time_remaining(
    hass: HomeAssistant, entry, api
) -> None:
    await setup_entry(hass, entry)

    idle = hass.states.get("sensor.washer_5_status")
    assert idle.state == "available"
    assert idle.attributes["machine_name"] == "Machine Node - 5"
    assert idle.attributes["machine_number"] == "0005"
    assert idle.attributes["machine_type"] == "Frontload Washer"
    assert idle.attributes["display_text"] == "oPEn"
    idle_remaining = hass.states.get("sensor.washer_5_time_remaining")
    assert idle_remaining.state == STATE_UNKNOWN

    running = hass.states.get("sensor.washer_1_status")
    assert running.state == "in_use"
    assert hass.states.get("sensor.washer_1_time_remaining").state == "6"

    offline = hass.states.get("sensor.dryer_6_status")
    assert offline.state == "network_error"


async def test_machines_are_devices_of_the_room(
    hass: HomeAssistant, entry, api
) -> None:
    await setup_entry(hass, entry)
    registry = dr.async_get(hass)

    room = registry.async_get_device(identifiers={(DOMAIN, "8173")})
    machine = registry.async_get_device(identifiers={(DOMAIN, "1556154")})

    assert room.name == "Haas Hall"
    assert machine.name == "Washer 5"
    assert machine.model == "Frontload Washer"
    assert machine.via_device_id == room.id


async def test_new_machine_is_added_on_a_later_poll(
    hass: HomeAssistant, entry, api, machines_payload
) -> None:
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.washer_12_status") is None

    extra = dict(machines_payload[0])
    extra["id"] = "1556199"
    extra["machineName"] = "Machine Node - 12"
    extra["machineNumber"] = "0012"
    api.clear_requests()
    api.get(MACHINES_URL, json=[*machines_payload, extra])

    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_12_status").state == "available"


async def test_removed_machine_becomes_unavailable(
    hass: HomeAssistant, entry, api, machines_payload
) -> None:
    await setup_entry(hass, entry)

    api.clear_requests()
    api.get(MACHINES_URL, json=machines_payload[1:])

    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_5_status").state == STATE_UNAVAILABLE


async def test_expired_token_triggers_a_new_login(
    hass: HomeAssistant, entry, aioclient_mock, login_payload, machines_payload
) -> None:
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "a-token"},
    )
    aioclient_mock.get(MACHINES_URL, json=machines_payload)
    await setup_entry(hass, entry)

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "fresh-token"},
    )
    responses = iter(
        [
            AiohttpClientMockResponse("GET", URL(MACHINES_URL), status=401),
            AiohttpClientMockResponse(
                "GET", URL(MACHINES_URL), status=200, json=machines_payload
            ),
        ]
    )

    async def _next_response(method, url, data) -> AiohttpClientMockResponse:
        return next(responses)

    aioclient_mock.get(MACHINES_URL, side_effect=_next_response)

    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_5_status").state == "available"


async def test_rejected_credentials_start_reauth(
    hass: HomeAssistant, entry, aioclient_mock
) -> None:
    aioclient_mock.post("https://api.alliancelslabs.com/auth/login", status=401)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows[0]["context"]["source"] == "reauth"
