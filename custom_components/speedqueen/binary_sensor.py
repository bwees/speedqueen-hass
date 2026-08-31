"""Connectivity reporting for the Speed Queen status stream."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SpeedQueenConfigEntry, SpeedQueenCoordinator
from .entity import SpeedQueenEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SpeedQueenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the stream connectivity sensor."""
    async_add_entities([StreamConnectedSensor(entry.runtime_data)])


class StreamConnectedSensor(SpeedQueenEntity, BinarySensorEntity):
    """Reports whether the room is currently streaming live updates."""

    _attr_translation_key = "stream_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SpeedQueenCoordinator) -> None:
        """Initialise the connectivity sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.room_id}_stream_connected"

    @property
    def is_on(self) -> bool:
        """Whether the websocket subscription is live."""
        return self.coordinator.connected

    @property
    def available(self) -> bool:
        """Always available, so a dropped stream stays visible."""
        return True
