"""Sensors for Speed Queen laundry rooms."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ROOM_NAME, DOMAIN
from .coordinator import SpeedQueenConfigEntry, SpeedQueenCoordinator
from .models import Machine, RoomData

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class RoomSensorDescription(SensorEntityDescription):
    """Describes a room level statistic."""

    value_fn: Callable[[RoomData], int | None]
    total_fn: Callable[[RoomData], int] | None = None


ROOM_SENSORS: tuple[RoomSensorDescription, ...] = (
    RoomSensorDescription(
        key="washers_available",
        translation_key="washers_available",
        icon="mdi:washing-machine",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda room: room.available_count(room.washers),
        total_fn=lambda room: len(room.washers),
    ),
    RoomSensorDescription(
        key="dryers_available",
        translation_key="dryers_available",
        icon="mdi:tumble-dryer",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda room: room.available_count(room.dryers),
        total_fn=lambda room: len(room.dryers),
    ),
    RoomSensorDescription(
        key="next_washer",
        translation_key="next_washer",
        icon="mdi:washing-machine",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda room: _to_minutes(room.soonest_available_seconds(room.washers)),
    ),
    RoomSensorDescription(
        key="next_dryer",
        translation_key="next_dryer",
        icon="mdi:tumble-dryer",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda room: _to_minutes(room.soonest_available_seconds(room.dryers)),
    ),
)


def _to_minutes(seconds: int | None) -> int | None:
    """Round a duration up to whole minutes."""
    return None if seconds is None else math.ceil(seconds / 60)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SpeedQueenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the room statistics and one pair of sensors per machine."""
    coordinator = entry.runtime_data
    async_add_entities(
        RoomStatSensor(coordinator, description) for description in ROOM_SENSORS
    )

    known: set[str] = set()

    @callback
    def _async_add_new_machines() -> None:
        new = [
            machine for machine in coordinator.data.machines if machine.id not in known
        ]
        if not new:
            return
        known.update(machine.id for machine in new)
        async_add_entities(
            sensor
            for machine in new
            for sensor in (
                MachineStatusSensor(coordinator, machine.id),
                MachineTimeRemainingSensor(coordinator, machine.id),
            )
        )

    _async_add_new_machines()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_machines))


class SpeedQueenEntity(CoordinatorEntity[SpeedQueenCoordinator]):
    """Base entity carrying the room device information."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SpeedQueenCoordinator) -> None:
        """Initialise the entity for the coordinator's room."""
        super().__init__(coordinator)
        self._room_name = coordinator.config_entry.data[CONF_ROOM_NAME]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.room_id)},
            name=self._room_name,
            manufacturer="Speed Queen",
            model="Laundry Room",
        )


class RoomStatSensor(SpeedQueenEntity, SensorEntity):
    """A statistic covering every machine of one kind in the room."""

    entity_description: RoomSensorDescription

    def __init__(
        self, coordinator: SpeedQueenCoordinator, description: RoomSensorDescription
    ) -> None:
        """Initialise the statistic sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.room_id}_{description.key}"

    @property
    def native_value(self) -> int | None:
        """Current value of the statistic."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        """Expose the machine count the statistic was drawn from."""
        if self.entity_description.total_fn is None:
            return None
        return {"total": self.entity_description.total_fn(self.coordinator.data)}


class MachineSensor(SpeedQueenEntity, SensorEntity):
    """Base entity for a sensor belonging to one machine."""

    def __init__(self, coordinator: SpeedQueenCoordinator, machine_id: str) -> None:
        """Initialise the machine sensor."""
        super().__init__(coordinator)
        self._machine_id = machine_id
        machine = self.machine
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, machine_id)},
            name=machine.display_name if machine else machine_id,
            manufacturer="Speed Queen",
            model=machine.type_name if machine else None,
            serial_number=machine.serial_number if machine else None,
            via_device=(DOMAIN, coordinator.room_id),
        )

    @property
    def machine(self) -> Machine | None:
        """The machine this sensor tracks, if it is still reported."""
        return next(
            (
                machine
                for machine in self.coordinator.data.machines
                if machine.id == self._machine_id
            ),
            None,
        )

    @property
    def available(self) -> bool:
        """Whether the machine is still present in the room."""
        return super().available and self.machine is not None


class MachineStatusSensor(MachineSensor):
    """Reports what a machine is currently doing."""

    _attr_translation_key = "machine_status"

    def __init__(self, coordinator: SpeedQueenCoordinator, machine_id: str) -> None:
        """Initialise the status sensor."""
        super().__init__(coordinator, machine_id)
        self._attr_unique_id = f"{machine_id}_status"

    @property
    def icon(self) -> str:
        """Icon matching the machine kind."""
        machine = self.machine
        if machine and machine.is_dryer:
            return "mdi:tumble-dryer"
        return "mdi:washing-machine"

    @property
    def native_value(self) -> str | None:
        """The machine status, lowercased for use in templates."""
        machine = self.machine
        return machine.status.lower() if machine else None

    @property
    def extra_state_attributes(self) -> dict[str, str | int | bool | None] | None:
        """Extra detail the app shows alongside the status."""
        machine = self.machine
        if machine is None:
            return None
        return {
            "machine_name": machine.name,
            "machine_number": machine.number,
            "machine_type": machine.type_name,
            "model_number": machine.model_number,
            "door_open": machine.is_door_open,
            "display_text": machine.display_text,
            "link_quality": machine.link_quality,
        }


class MachineTimeRemainingSensor(MachineSensor):
    """Reports how long a running machine has left."""

    _attr_translation_key = "time_remaining"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, coordinator: SpeedQueenCoordinator, machine_id: str) -> None:
        """Initialise the time remaining sensor."""
        super().__init__(coordinator, machine_id)
        self._attr_unique_id = f"{machine_id}_time_remaining"

    @property
    def native_value(self) -> int | None:
        """Minutes left in the cycle, or None when the machine is idle."""
        machine = self.machine
        return _to_minutes(machine.time_remaining) if machine else None
