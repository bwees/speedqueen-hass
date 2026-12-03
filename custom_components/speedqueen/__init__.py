"""The Speed Queen integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .coordinator import SpeedQueenConfigEntry, SpeedQueenCoordinator
from .entity import room_device_info

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SpeedQueenConfigEntry) -> bool:
    """Set up Speed Queen from a config entry."""
    coordinator = SpeedQueenCoordinator(hass, entry)
    await coordinator.async_start()
    room_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **room_device_info(coordinator)
    )
    coordinator.room_device_id = room_device.id
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SpeedQueenConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
