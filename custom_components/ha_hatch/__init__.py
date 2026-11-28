"""The Hatch integration."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .hatch_data_update_coordinator import (
    FAVORITE_SLOTS_STORE_VERSION,
    RESTORE_ALARM_SLOTS_STORE_VERSION,
    HatchConfigEntry,
    HatchDataUpdateCoordinator,
    favorite_slots_store_key,
    restore_alarm_slots_store_key,
)
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Set up the Hatch integration."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, config_entry: HatchConfigEntry) -> bool:
    """Set up the platform from a config entry."""
    email = config_entry.data[CONF_EMAIL]
    password = config_entry.data[CONF_PASSWORD]

    coordinator = HatchDataUpdateCoordinator(
        hass=hass,
        email=email,
        password=password,
        config_entry=config_entry,
    )
    config_entry.runtime_data = coordinator
    await coordinator.async_load_restore_alarm_slots()
    await coordinator.async_load_favorite_slots()
    await coordinator.async_config_entry_first_refresh()
    async_remove_derived_mac_connections(hass, config_entry)

    await hass.config_entries.async_forward_entry_setups(config_entry, PLATFORMS)
    coordinator.async_start_alarm_refresh()

    if not config_entry.update_listeners:
        config_entry.add_update_listener(async_update_options)

    return True


def derived_mac_connection(mac: str) -> tuple[str, str]:
    """Return the MAC connection that earlier versions derived from a device's MAC.

    They also registered the device's MAC with its last digit replaced by 0,
    which merged devices whose MACs differ only in that digit.

    Args:
        mac: The MAC address Hatch reports for the device.

    Returns:
        The derived connection.
    """
    return (dr.CONNECTION_NETWORK_MAC, dr.format_mac(f"{mac[:-1]}0"))


@callback
def async_remove_derived_mac_connections(
    hass: HomeAssistant, config_entry: HatchConfigEntry
) -> None:
    """Remove the derived MAC connection from this account's registered devices.

    Devices are now registered with only the MAC that Hatch reports.

    Args:
        hass: Home Assistant instance.
        config_entry: The account's config entry.
    """
    device_registry = dr.async_get(hass)
    for rest_device in config_entry.runtime_data.rest_devices:
        device = device_registry.async_get_device_by_identifier(
            (DOMAIN, rest_device.thing_name), config_entry.entry_id
        )
        if device is None:
            continue
        derived = derived_mac_connection(rest_device.mac)
        if derived in device.connections and derived[1] != dr.format_mac(rest_device.mac):
            _LOGGER.debug("Removing derived MAC %s from %s", derived[1], rest_device.device_name)
            device_registry.async_update_device(
                device.id, new_connections=device.connections - {derived}
            )


async def async_update_options(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Reload the config entry when its options change."""
    await hass.config_entries.async_reload(config_entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, config_entry: HatchConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("unload entry")
    unload_ok = await hass.config_entries.async_unload_platforms(config_entry, PLATFORMS)
    if unload_ok:
        await config_entry.runtime_data.async_shutdown()

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Drop the alarm and favorite slots stored for a removed entry.

    Args:
        hass: Home Assistant instance.
        config_entry: The entry being removed.
    """
    await Store(
        hass,
        RESTORE_ALARM_SLOTS_STORE_VERSION,
        restore_alarm_slots_store_key(config_entry.entry_id),
    ).async_remove()
    await Store(
        hass,
        FAVORITE_SLOTS_STORE_VERSION,
        favorite_slots_store_key(config_entry.entry_id),
    ).async_remove()
