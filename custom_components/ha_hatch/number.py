"""Number platform for Hatch devices."""

from __future__ import annotations

import logging

from hatch_rest_api import RestDevice, RestoreV5
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .commands import translate_command_errors
from .hatch_data_update_coordinator import HatchConfigEntry, HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity, async_add_device_entities

_LOGGER = logging.getLogger(__name__)
# The coordinator does the updating; commands need no limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HatchConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the platform from a config entry."""
    coordinator = config_entry.runtime_data

    def entities_for_device(rest_device: RestDevice) -> list[NumberEntity]:
        entities: list[NumberEntity] = []
        # RestoreV4 subclasses RestoreV5, so this covers both.
        if isinstance(rest_device, RestoreV5):
            entities.append(
                ClockDaytimeBrightnessNumber(
                    coordinator=coordinator,
                    thing_name=rest_device.thing_name,
                )
            )
            entities.append(
                ClockNighttimeBrightnessNumber(
                    coordinator=coordinator,
                    thing_name=rest_device.thing_name,
                )
            )
        return entities

    async_add_device_entities(config_entry, async_add_entities, entities_for_device)


class ClockDaytimeBrightnessNumber(HatchEntity[RestoreV5], NumberEntity):
    """Clock daytime brightness number."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-sunny"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: HatchDataUpdateCoordinator, thing_name: str) -> None:
        """Initialize the clock daytime brightness number."""
        super().__init__(
            coordinator=coordinator,
            thing_name=thing_name,
            entity_type="Clock Daytime Brightness",
        )

    @property
    def native_value(self) -> float | None:
        """Return the native value."""
        return self.rest_device.clock_daytime

    @translate_command_errors
    async def async_set_native_value(self, value: float) -> None:
        """Set the native value."""
        await self.rest_device.async_command(
            self.rest_device.set_clock, daytime_brightness=int(value)
        )


class ClockNighttimeBrightnessNumber(HatchEntity[RestoreV5], NumberEntity):
    """Clock nighttime brightness number."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-night"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: HatchDataUpdateCoordinator, thing_name: str) -> None:
        """Initialize the clock nighttime brightness number."""
        super().__init__(
            coordinator=coordinator,
            thing_name=thing_name,
            entity_type="Clock Nighttime Brightness",
        )

    @property
    def native_value(self) -> float | None:
        """Return the native value."""
        return self.rest_device.clock_nighttime

    @translate_command_errors
    async def async_set_native_value(self, value: float) -> None:
        """Set the native value."""
        await self.rest_device.async_command(
            self.rest_device.set_clock, nighttime_brightness=int(value)
        )
