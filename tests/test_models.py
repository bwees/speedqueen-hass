"""Tests for the Speed Queen data models."""

from __future__ import annotations

from typing import Any

from custom_components.speedqueen.models import Machine, Room, RoomData


def build_room(machines_payload: list[dict[str, Any]]) -> RoomData:
    """Build room data from a captured machines response."""
    return RoomData(machines=tuple(Machine.from_json(m) for m in machines_payload))


def test_machine_parses_captured_payload(machines_payload) -> None:
    """A machine entry is mapped onto the model fields."""
    machine = Machine.from_json(machines_payload[0])

    assert machine.id == "1556154"
    assert machine.name == "Machine Node - 5"
    assert machine.number == "0005"
    assert machine.type_name == "Frontload Washer"
    assert machine.serial_number == "2206062393"
    assert machine.is_washer
    assert not machine.is_dryer
    assert machine.status == "AVAILABLE"
    assert machine.is_available
    assert machine.link_quality == 65
    assert machine.display_text == "oPEn"


def test_display_name_describes_the_machine_kind(machines_payload) -> None:
    """Node names are replaced with the machine kind and its room number."""
    washer = Machine.from_json(machines_payload[0])
    dryer = Machine.from_json(machines_payload[5])

    assert washer.name == "Machine Node - 5"
    assert washer.display_name == "Washer 5"
    assert dryer.display_name == "Dryer 6"


def test_display_name_falls_back_to_the_api_name() -> None:
    """A machine with no usable number keeps the name the API gave it."""
    machine = Machine.from_json(
        {"id": 1, "machineName": "Spare", "machineNumber": "0000", "isWasher": True}
    )

    assert machine.display_name == "Spare"


def test_machine_handles_missing_status() -> None:
    """A machine without a status block still parses."""
    machine = Machine.from_json({"id": 1, "machineNumber": "0001", "isDryer": True})

    assert machine.status == "UNKNOWN"
    assert machine.name == "Machine 0001"
    assert machine.time_remaining is None
    assert not machine.is_available


def test_time_remaining_ignored_unless_running(machines_payload) -> None:
    """Idle machines report a default cycle length that must not leak out."""
    available = Machine.from_json(machines_payload[0])
    running = Machine.from_json(machines_payload[1])

    assert available.remaining_seconds == 1808
    assert available.time_remaining is None
    assert running.time_remaining == 358


def test_room_splits_washers_and_dryers(machines_payload) -> None:
    """Machines are grouped by kind."""
    room = build_room(machines_payload)

    assert len(room.machines) == 11
    assert len(room.washers) == 5
    assert len(room.dryers) == 6


def test_available_counts(machines_payload) -> None:
    """Only machines reporting AVAILABLE are counted as free."""
    room = build_room(machines_payload)

    assert room.available_count(room.washers) == 1
    assert room.available_count(room.dryers) == 0


def test_soonest_available_is_zero_when_one_is_free(machines_payload) -> None:
    """A free machine means no waiting."""
    room = build_room(machines_payload)

    assert room.soonest_available_seconds(room.washers) == 0


def test_soonest_available_uses_shortest_running_cycle(machines_payload) -> None:
    """With everything busy, the shortest running cycle wins."""
    room = build_room(machines_payload)

    assert room.soonest_available_seconds(room.dryers) == 671


def test_soonest_available_is_none_when_nothing_is_running() -> None:
    """Machines that are neither free nor running give no estimate."""
    broken = Machine.from_json(
        {
            "id": 1,
            "isDryer": True,
            "currentStatus": {"statusId": "NETWORK_ERROR", "remainingSeconds": 3600},
        }
    )
    room = RoomData(machines=(broken,))

    assert room.soonest_available_seconds(room.dryers) is None


def test_room_full_name_avoids_repeating_the_location() -> None:
    """Room labels stay readable when the room name repeats its location."""
    assert Room("1", "Briggs Hall", "Briggs Hall").full_name == "Briggs Hall"
    assert (
        Room("2", "Aston Hall NW - FL 1", "Aston Hall NW").full_name
        == "Aston Hall NW - FL 1"
    )
    assert Room("3", "Basement", "Briggs Hall").full_name == "Briggs Hall - Basement"


def test_with_status_applies_a_websocket_payload(
    machines_payload, websocket_events
) -> None:
    """A pushed status payload updates the live fields but not the metadata."""
    machine = Machine.from_json(machines_payload[7])
    event = next(e for e in websocket_events if e["machineId"] == machine.id)

    updated = machine.with_status(event["data"])

    assert updated.name == machine.name
    assert updated.is_dryer
    assert updated.serial_number == machine.serial_number
    assert updated.remaining_seconds == event["data"]["remainingSeconds"]
    assert updated.status == event["data"]["statusId"]


def test_with_machine_status_replaces_only_that_machine(
    machines_payload, websocket_events
) -> None:
    """Pushing a status leaves every other machine untouched."""
    room = build_room(machines_payload)
    event = websocket_events[1]

    updated = room.with_machine_status(event["machineId"], event["data"])

    assert updated is not room
    changed = next(m for m in updated.machines if m.id == event["machineId"])
    assert changed.remaining_seconds == event["data"]["remainingSeconds"]
    unchanged = [m for m in updated.machines if m.id != event["machineId"]]
    assert unchanged == [m for m in room.machines if m.id != event["machineId"]]


def test_with_machine_status_ignores_unknown_machines(machines_payload) -> None:
    """A machine missing from the roster is left for the next refresh."""
    room = build_room(machines_payload)

    assert room.with_machine_status("9999999", {"statusId": "IN_USE"}) is room
