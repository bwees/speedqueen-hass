"""Shared entity base for the Speed Queen integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ROOM_NAME, DOMAIN
from .coordinator import SpeedQueenCoordinator


def room_device_info(coordinator: SpeedQueenCoordinator) -> DeviceInfo:
    """Device information for the coordinator's laundry room."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.room_id)},
        name=coordinator.config_entry.data[CONF_ROOM_NAME],
        manufacturer="Speed Queen",
        model="Laundry Room",
    )


class SpeedQueenEntity(CoordinatorEntity[SpeedQueenCoordinator]):
    """Base entity carrying the room device information."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SpeedQueenCoordinator) -> None:
        """Initialise the entity for the coordinator's room."""
        super().__init__(coordinator)
        self._room_name = coordinator.config_entry.data[CONF_ROOM_NAME]
        self._attr_device_info = room_device_info(coordinator)
