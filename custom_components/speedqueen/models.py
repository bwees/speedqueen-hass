"""Data models for the Speed Queen integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Self

STATUS_AVAILABLE = "AVAILABLE"
STATUS_IN_USE = "IN_USE"


@dataclass(frozen=True, slots=True)
class Machine:
    """A single washer or dryer in a laundry room."""

    id: str
    name: str
    number: str
    type_name: str
    model_number: str | None
    serial_number: str | None
    is_washer: bool
    is_dryer: bool
    status: str
    remaining_seconds: int | None
    is_door_open: bool
    link_quality: int | None
    display_text: str | None

    @property
    def display_name(self) -> str:
        """Name for the device registry.

        The API only reports node names such as "Machine Node - 5", which do not
        say whether the machine washes or dries, so build the name from the
        machine kind and its room number instead.
        """
        number = self.number.lstrip("0")
        if not number:
            return self.name
        if self.is_washer:
            return f"Washer {number}"
        if self.is_dryer:
            return f"Dryer {number}"
        return self.name

    @property
    def is_available(self) -> bool:
        """Whether the machine is free to start a cycle."""
        return self.status == STATUS_AVAILABLE

    @property
    def is_running(self) -> bool:
        """Whether the machine is part way through a cycle."""
        return self.status == STATUS_IN_USE

    @property
    def time_remaining(self) -> int | None:
        """Seconds left in the running cycle, or None when not running.

        The API keeps reporting the default cycle length on idle machines, so
        the raw value is only meaningful while the machine is in use.
        """
        return self.remaining_seconds if self.is_running else None

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        """Build a machine from a /rooms/{id}/machines list entry."""
        status = data.get("currentStatus") or {}
        machine_type = data.get("machineType") or {}
        display = (status.get("displayStatus") or {}).get("values") or []
        return cls(
            id=str(data["id"]),
            name=data.get("machineName") or f"Machine {data.get('machineNumber')}",
            number=str(data.get("machineNumber") or ""),
            type_name=machine_type.get("typeName") or "Machine",
            model_number=data.get("modelNumber"),
            serial_number=data.get("serialNumber"),
            is_washer=bool(data.get("isWasher")),
            is_dryer=bool(data.get("isDryer")),
            status=str(status.get("statusId") or "UNKNOWN"),
            remaining_seconds=status.get("remainingSeconds"),
            is_door_open=bool(status.get("isDoorOpen")),
            link_quality=status.get("linkQualityIndicator"),
            display_text=" ".join(part.strip() for part in display) or None,
        )


@dataclass(frozen=True, slots=True)
class Room:
    """A laundry room that machines belong to."""

    id: str
    name: str
    location_name: str

    @property
    def full_name(self) -> str:
        """Room name qualified by its location, for picker labels."""
        if not self.location_name or self.name.startswith(self.location_name):
            return self.name
        return f"{self.location_name} - {self.name}"


@dataclass(frozen=True, slots=True)
class Session:
    """The result of a successful login."""

    token: str
    user_id: str
    organization_id: str
    geo_boundary_id: str


@dataclass(frozen=True, slots=True)
class RoomData:
    """A snapshot of every machine in a room, plus room level statistics."""

    machines: tuple[Machine, ...]

    @property
    def washers(self) -> tuple[Machine, ...]:
        """Every washer in the room."""
        return tuple(machine for machine in self.machines if machine.is_washer)

    @property
    def dryers(self) -> tuple[Machine, ...]:
        """Every dryer in the room."""
        return tuple(machine for machine in self.machines if machine.is_dryer)

    def available_count(self, machines: tuple[Machine, ...]) -> int:
        """How many of the given machines are free right now."""
        return sum(1 for machine in machines if machine.is_available)

    def soonest_available_seconds(self, machines: tuple[Machine, ...]) -> int | None:
        """Seconds until one of the given machines frees up.

        Zero when one is already free, and None when every machine is
        unavailable for a reason other than a running cycle.
        """
        if any(machine.is_available for machine in machines):
            return 0
        running = [
            machine.time_remaining
            for machine in machines
            if machine.time_remaining is not None
        ]
        return min(running) if running else None
