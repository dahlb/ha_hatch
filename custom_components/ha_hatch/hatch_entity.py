"""Base entity for Hatch devices."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
import logging
import re
from typing import cast

from hatch_rest_api import RestDevice
from hatch_rest_api.shadow_client_subscriber import ShadowClientSubscriberMixin
from homeassistant.core import callback
import homeassistant.helpers.device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .hatch_data_update_coordinator import HatchConfigEntry, HatchDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


def entity_translation_key(entity_type: str) -> str:
    """Return the translation key for an entity type, e.g. ``clock_24_hour``.

    Args:
        entity_type: The entity type, such as "Clock 24-Hour".

    Returns:
        The entity type in lower case, with each run of other characters as ``_``.
    """
    return re.sub(r"[^a-z0-9]+", "_", entity_type.lower()).strip("_")


@callback
def async_add_device_entities(
    config_entry: HatchConfigEntry,
    async_add_entities: AddEntitiesCallback,
    entities_for_device: Callable[[RestDevice], Iterable[Entity]],
) -> None:
    """Add each device's entities, now and for devices added to the account later.

    The coordinator replaces the account's devices on every login, so a device
    added in the Hatch app appears without reloading the integration. A device
    that left the account, and was removed from Home Assistant, gets its
    entities again if it comes back.

    Args:
        config_entry: The account's config entry.
        async_add_entities: The platform's add-entities callback.
        entities_for_device: Builds the platform's entities for one device.
    """
    coordinator = config_entry.runtime_data
    known_thing_names: set[str] = set()

    @callback
    def async_add_new_devices() -> None:
        current = {device.thing_name: device for device in coordinator.rest_devices}
        if departed := known_thing_names - current.keys():
            # Forget a device once it is gone from the device registry, which
            # removes its entities, so that it gets new ones if it comes back.
            device_registry = dr.async_get(coordinator.hass)
            known_thing_names.difference_update(
                thing_name
                for thing_name in departed
                if device_registry.async_get_device_by_identifier(
                    (DOMAIN, thing_name), config_entry.entry_id
                )
                is None
            )
        new_thing_names = current.keys() - known_thing_names
        if not new_thing_names:
            return
        known_thing_names.update(new_thing_names)
        entities = [
            entity
            for thing_name in sorted(new_thing_names)
            for entity in entities_for_device(current[thing_name])
        ]
        if entities:
            async_add_entities(entities)

    async_add_new_devices()
    config_entry.async_on_unload(coordinator.async_add_listener(async_add_new_devices))


class HatchEntity[DeviceT: ShadowClientSubscriberMixin](
    CoordinatorEntity[HatchDataUpdateCoordinator]
):
    """Base class for Hatch entities.

    ``DeviceT`` is the hatch_rest_api class, or shared base class, of the devices
    the entity is created for, such as ``HatchEntity[RestPlus]``.

    The entity is named by its ``translation_key`` (from ``strings.json``), and
    Home Assistant puts the device's name in front of it, so renaming a device
    renames its entities.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HatchDataUpdateCoordinator,
        thing_name: str,
        entity_type: str,
        *,
        translation_key: str | None = None,
        translation_placeholders: Mapping[str, str] | None = None,
    ) -> None:
        """Initialize the hatch entity.

        Args:
            coordinator: The account's coordinator.
            thing_name: The device's AWS IoT thing name.
            entity_type: What the entity is, such as "Light"; it makes the unique id
                and, unless ``translation_key`` is given, the translation key.
            translation_key: The entity's translation key, if not from ``entity_type``.
            translation_placeholders: Values for the placeholders in the name.
        """
        super().__init__(coordinator=coordinator, context=thing_name)
        self._last_rest_device = cast("DeviceT", coordinator.rest_device_by_thing_name(thing_name))
        self._attr_unique_id = f"{thing_name}_{entity_type.lower().replace(' ', '_')}"
        self._attr_translation_key = translation_key or entity_translation_key(entity_type)
        if translation_placeholders is not None:
            self._attr_translation_placeholders = dict(translation_placeholders)
        self._attr_device_info = DeviceInfo(
            connections={(dr.CONNECTION_NETWORK_MAC, dr.format_mac(self.rest_device.mac))},
            identifiers={(DOMAIN, thing_name)},
            manufacturer="Hatch",
            model=self.rest_device.__class__.__name__,
            name=self.rest_device.device_name,
            sw_version=self.rest_device.firmware_version,
        )

    @property
    def available(self) -> bool:
        """Whether the coordinator is up and still has this entity's device.

        A reconnect replaces every device, and one removed from the account in
        the meantime is gone; its entities are then unavailable.
        """
        return (
            super().available
            and self.coordinator.rest_device_by_thing_name(self.coordinator_context) is not None
        )

    @property
    def rest_device(self) -> DeviceT:
        """Return the Hatch device for this entity.

        Each login replaces the account's device objects, so this looks the
        device up by thing name. Once the device is gone from the account the
        entity is unavailable, but Home Assistant still reads attributes such
        as its icon, and removing the entity takes a moment: until then this
        returns the last device seen, rather than None.
        """
        rest_device = self.coordinator.rest_device_by_thing_name(self.coordinator_context)
        if rest_device is not None:
            self._last_rest_device = cast("DeviceT", rest_device)
        return self._last_rest_device

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.schedule_update_ha_state()
