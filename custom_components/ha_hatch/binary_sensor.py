"""Binary sensor platform for Hatch devices."""

from __future__ import annotations

from logging import getLogger

from hatch_rest_api import RestDevice
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .hatch_data_update_coordinator import HatchConfigEntry, HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity, async_add_device_entities

_LOGGER = getLogger(__name__)
# The coordinator does the updating; commands need no limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, config_entry: HatchConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the platform from a config entry."""
    coordinator = config_entry.runtime_data
    async_add_device_entities(
        config_entry,
        async_add_entities,
        lambda rest_device: [
            HatchOnlineSensor(coordinator=coordinator, thing_name=rest_device.thing_name)
        ],
    )


class HatchOnlineSensor(HatchEntity[RestDevice], BinarySensorEntity):
    """Hatch online sensor."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: HatchDataUpdateCoordinator, thing_name: str) -> None:
        """Initialize the hatch online sensor."""
        super().__init__(coordinator=coordinator, thing_name=thing_name, entity_type="Wifi")
        self.entity_description = BinarySensorEntityDescription(
            key=f"#{self._attr_unique_id}-online",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            icon="mdi:wifi-check",
        )

    @property
    def is_on(self) -> bool:
        """Return whether the entity is on."""
        return bool(self.rest_device.is_online)

    @property
    def icon(self) -> str | None:
        """Return the icon to use in the frontend."""
        if self.is_on:
            return self.entity_description.icon
        return "mdi:wifi-strength-outline"
