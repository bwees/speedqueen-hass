"""Tests for the Speed Queen sensors."""

from __future__ import annotations

from conftest import MACHINES_URL, setup_entry
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.speedqueen.const import DOMAIN, ROSTER_INTERVAL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util


async def test_setup_creates_entities_for_every_machine(
    hass: HomeAssistant, entry, api, stub_stream
) -> None:
    await setup_entry(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    entities = [
        state.entity_id
        for state in hass.states.async_all("sensor")
        if state.entity_id.startswith(("sensor.washer_", "sensor.dryer_"))
    ]
    assert len(entities) == 22


async def test_room_statistics(hass: HomeAssistant, entry, api, stub_stream) -> None:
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
    hass: HomeAssistant, entry, api, stub_stream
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
    hass: HomeAssistant, entry, api, stub_stream
) -> None:
    await setup_entry(hass, entry)
    registry = dr.async_get(hass)

    room = registry.async_get_device_by_identifier((DOMAIN, "8173"), entry.entry_id)
    machine = registry.async_get_device_by_identifier(
        (DOMAIN, "1556154"), entry.entry_id
    )

    assert room.name == "Haas Hall"
    assert machine.name == "Washer 5"
    assert machine.model == "Frontload Washer"
    assert machine.via_device_id == room.id


async def test_removed_machine_becomes_unavailable(
    hass: HomeAssistant, entry, api, stub_stream, machines_payload
) -> None:
    await setup_entry(hass, entry)

    api.clear_requests()
    api.get(MACHINES_URL, json=machines_payload[1:])

    async_fire_time_changed(hass, dt_util.utcnow() + ROSTER_INTERVAL)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.washer_5_status").state == STATE_UNAVAILABLE
