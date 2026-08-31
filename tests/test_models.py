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
