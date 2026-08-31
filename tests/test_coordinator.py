"""Tests for how the coordinator combines the roster with pushed updates."""

from __future__ import annotations

import pytest
from conftest import LOGIN_URL, MACHINES_URL, setup_entry
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.speedqueen.api import AUTH_TOKEN_HEADER
from custom_components.speedqueen.const import DOMAIN, ROSTER_INTERVAL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util


@pytest.fixture(name="events")
def events_fixture(websocket_events) -> dict[str, dict]:
    """Return the captured events keyed by machine."""
    return {event["machineId"]: event for event in websocket_events}


async def test_the_room_is_subscribed_to_on_setup(
    hass, entry, api, stub_stream
) -> None:
    await setup_entry(hass, entry)

    assert len(stub_stream) == 1
    assert stub_stream[0].room_id == "8173"


async def test_pushed_status_updates_a_machine(
    hass: HomeAssistant, entry, api, stub_stream, events
) -> None:
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.dryer_8_time_remaining").state == "12"
    roster_requests = len(api.mock_calls)

    event = events["1556157"]
    stub_stream[0].push(event["machineId"], event["data"])
    await hass.async_block_till_done()

    assert hass.states.get("sensor.dryer_8_time_remaining").state == "33"
    assert hass.states.get("sensor.dryer_8_status").state == "in_use"
    assert len(api.mock_calls) == roster_requests


async def test_pushed_status_updates_the_room_statistics(
    hass: HomeAssistant, entry, api, stub_stream, events
) -> None:
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.haas_hall_dryers_available").state == "0"

    event = events["1556159"]
    stub_stream[0].push(event["machineId"], {**event["data"], "statusId": "AVAILABLE"})
    await hass.async_block_till_done()

    assert hass.states.get("sensor.haas_hall_dryers_available").state == "1"
    assert hass.states.get("sensor.haas_hall_next_dryer_available_in").state == "0"


async def test_pushed_status_for_an_unknown_machine_is_ignored(
    hass: HomeAssistant, entry, api, stub_stream, events
) -> None:
    await setup_entry(hass, entry)
    before = hass.states.async_all("sensor")

    stub_stream[0].push("9999999", events["1556157"]["data"])
    await hass.async_block_till_done()

    assert hass.states.async_all("sensor") == before


async def test_the_roster_is_refreshed_periodically(
    hass: HomeAssistant, entry, api, stub_stream, machines_payload
) -> None:
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.washer_12_status") is None

    extra = {**machines_payload[0], "id": "1556199", "machineNumber": "0012"}
    api.clear_requests()
    api.get(MACHINES_URL, json=[*machines_payload, extra])

    async_fire_time_changed(hass, dt_util.utcnow() + ROSTER_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_12_status").state == "available"


async def test_pushed_updates_do_not_delay_the_roster_refresh(
    hass: HomeAssistant, entry, api, stub_stream, events, machines_payload
) -> None:
    await setup_entry(hass, entry)

    extra = {**machines_payload[0], "id": "1556199", "machineNumber": "0012"}
    api.clear_requests()
    api.get(MACHINES_URL, json=[*machines_payload, extra])

    for offset in (10, 20):
        async_fire_time_changed(
            hass, dt_util.utcnow() + ROSTER_INTERVAL / 3 * offset / 10
        )
        event = events["1556157"]
        stub_stream[0].push(event["machineId"], event["data"])
        await hass.async_block_till_done()

    async_fire_time_changed(hass, dt_util.utcnow() + ROSTER_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_12_status").state == "available"


async def test_an_expired_token_is_renewed_for_the_roster(
    hass: HomeAssistant,
    entry,
    aioclient_mock,
    stub_stream,
    login_payload,
    machines_payload,
) -> None:
    aioclient_mock.post(
        LOGIN_URL, json=login_payload, headers={AUTH_TOKEN_HEADER: "a-token"}
    )
    aioclient_mock.get(MACHINES_URL, json=machines_payload)
    await setup_entry(hass, entry)

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        LOGIN_URL, json=login_payload, headers={AUTH_TOKEN_HEADER: "fresh-token"}
    )
    aioclient_mock.get(MACHINES_URL, status=401)

    async_fire_time_changed(hass, dt_util.utcnow() + ROSTER_INTERVAL)
    await hass.async_block_till_done()

    logins = [call for call in aioclient_mock.mock_calls if "login" in str(call[1])]
    assert len(logins) == 1


async def test_rejected_credentials_start_reauth(
    hass: HomeAssistant, entry, aioclient_mock, stub_stream
) -> None:
    aioclient_mock.post(LOGIN_URL, status=401)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows[0]["context"]["source"] == "reauth"


async def test_live_updates_sensor_follows_the_stream(
    hass: HomeAssistant, entry, api, stub_stream
) -> None:
    await setup_entry(hass, entry)
    assert hass.states.get("binary_sensor.haas_hall_live_updates").state == "off"

    stub_stream[0].set_connected(True)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.haas_hall_live_updates").state == "on"

    stub_stream[0].set_connected(False)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.haas_hall_live_updates").state == "off"
