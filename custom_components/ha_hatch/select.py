"""Select platform for Hatch devices."""

from __future__ import annotations

import logging

from hatch_rest_api import RestDevice, Restore, RestoreV5
from hatch_rest_api.const import (
    CLOCK_TURN_OFF_MODE_ALWAYS,
    CLOCK_TURN_OFF_MODE_CUSTOM,
    CLOCK_TURN_OFF_MODE_NEVER,
)
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .commands import translate_command_errors
from .hatch_data_update_coordinator import HatchConfigEntry, HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity, async_add_device_entities
from .restore_entities import RestoreClockMode, RestoreRoutineStep

_LOGGER = logging.getLogger(__name__)
# The coordinator does the updating; commands need no limit.
PARALLEL_UPDATES = 0

MODE_ALWAYS_ON = "Always On"
MODE_ALWAYS_OFF = "Always Off"
MODE_OFF_AT_NIGHT = "Off at Night"

OPTION_TO_TURN_OFF_MODE = {
    MODE_ALWAYS_ON: CLOCK_TURN_OFF_MODE_NEVER,
    MODE_OFF_AT_NIGHT: CLOCK_TURN_OFF_MODE_CUSTOM,
    MODE_ALWAYS_OFF: CLOCK_TURN_OFF_MODE_ALWAYS,
}
TURN_OFF_MODE_TO_OPTION = {mode: option for option, mode in OPTION_TO_TURN_OFF_MODE.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HatchConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the platform from a config entry."""
    coordinator = config_entry.runtime_data

    def entities_for_device(rest_device: RestDevice) -> list[SelectEntity]:
        # RestoreV4 subclasses RestoreV5, so this covers both.
        if isinstance(rest_device, RestoreV5):
            return [ClockModeSelect(coordinator=coordinator, thing_name=rest_device.thing_name)]
        if isinstance(rest_device, Restore):
            return [
                RestoreRoutineStep(coordinator=coordinator, thing_name=rest_device.thing_name),
                RestoreClockMode(coordinator=coordinator, thing_name=rest_device.thing_name),
            ]
        return []

    async_add_device_entities(config_entry, async_add_entities, entities_for_device)


class ClockModeSelect(HatchEntity[RestoreV5], SelectEntity):
    """Clock mode select."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-time-four-outline"

    def __init__(self, coordinator: HatchDataUpdateCoordinator, thing_name: str) -> None:
        """Initialize the clock mode select."""
        super().__init__(
            coordinator=coordinator,
            thing_name=thing_name,
            entity_type="Clock Mode",
        )
        self._attr_options = [MODE_ALWAYS_ON, MODE_OFF_AT_NIGHT, MODE_ALWAYS_OFF]

    @property
    def current_option(self) -> str | None:
        """Return the selected option."""
        dev = self.rest_device
        mode = dev.clock_turn_off_mode
        if mode is not None and (option := TURN_OFF_MODE_TO_OPTION.get(mode)) is not None:
            return option
        # Fall back to the display flag until the mode field has been parsed.
        return MODE_ALWAYS_OFF if not dev.is_clock_on else MODE_ALWAYS_ON

    @translate_command_errors
    async def async_select_option(self, option: str) -> None:
        """Select an option.

        Args:
            option: One of the clock mode options.
        """
        mode = OPTION_TO_TURN_OFF_MODE.get(option)
        if mode is not None:
            await self.rest_device.async_command(self.rest_device.set_clock_turn_off_mode, mode)
