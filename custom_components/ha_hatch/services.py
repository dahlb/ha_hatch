"""Services for the Hatch integration."""

from __future__ import annotations

from typing import Any

from hatch_rest_api import Restore, RestoreIot, RestoreV5
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids
import probatio

from .alarm import alarm_reference_from_unique_id, normalize_alarm_weekdays
from .commands import hatch_command_errors
from .const import DOMAIN
from .hatch_data_update_coordinator import HatchDataUpdateCoordinator
from .restore_alarm_slots import restore_alarm_reference_from_unique_id

ATTR_WEEKDAYS = "weekdays"
SERVICE_SET_ALARM_WEEKDAYS = "set_alarm_weekdays"
ALARM_SERVICE_UNIQUE_ID_SUFFIXES = {"_switch"}
# The devices with alarms; RestoreV4 subclasses RestoreV5.
ALARM_DEVICE_CLASSES = (Restore, RestoreIot, RestoreV5)
# Any of an original Restore alarm's entities identifies it.
RESTORE_ALARM_SERVICE_UNIQUE_ID_SUFFIXES = {"_switch", "_time", "_repeat"}


def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration services."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_ALARM_WEEKDAYS):
        return

    async def async_set_alarm_weekdays(call: ServiceCall) -> None:
        await _async_set_alarm_weekdays(hass, call)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_ALARM_WEEKDAYS,
        async_set_alarm_weekdays,
        schema=cv.make_entity_service_schema(
            {probatio.Optional(ATTR_WEEKDAYS, default=list): _validate_weekdays}
        ),
    )


def _validate_weekdays(value: Any) -> list[str]:
    try:
        return normalize_alarm_weekdays(value)
    except ValueError as error:
        raise probatio.Invalid(str(error)) from error


async def _async_set_alarm_weekdays(
    hass: HomeAssistant,
    call: ServiceCall,
) -> None:
    alarm_targets = _alarm_targets_from_service_call(hass, call)
    if not alarm_targets:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_alarm_targets",
        )

    for _coordinator, rest_device, _alarm_id in alarm_targets.values():
        if not isinstance(rest_device, ALARM_DEVICE_CLASSES):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="alarm_weekdays_unsupported",
                translation_placeholders={"target": rest_device.device_name},
            )

    weekdays = call.data[ATTR_WEEKDAYS]
    for coordinator, rest_device, alarm_id in alarm_targets.values():
        with hatch_command_errors(rest_device.device_name):
            if isinstance(rest_device, Restore):
                # An edit gives the alarm a new id; the coordinator keeps its slot.
                await coordinator.async_set_restore_alarm_schedule(
                    rest_device, alarm_id, weekdays=weekdays
                )
            else:
                await rest_device.set_alarm_weekdays(alarm_id, weekdays)


type AlarmTarget = tuple[HatchDataUpdateCoordinator, Any, str]
"""The coordinator of the alarm's account, the alarm's device and the alarm id."""


def _alarm_targets_from_service_call(
    hass: HomeAssistant,
    call: ServiceCall,
) -> dict[tuple[str, str], AlarmTarget]:
    entity_registry = er.async_get(hass)
    targets: dict[tuple[str, str], AlarmTarget] = {}

    selected = async_extract_referenced_entity_ids(
        hass, TargetSelection(call.data), expand_group=True
    )

    for entity_id in selected.referenced:
        target = _alarm_target_from_entity_id(
            hass,
            entity_registry,
            entity_id,
            raise_if_not_alarm=True,
        )
        if target is not None:
            key, value = target
            targets[key] = value

    for entity_id in selected.indirectly_referenced:
        target = _alarm_target_from_entity_id(
            hass,
            entity_registry,
            entity_id,
            raise_if_not_alarm=False,
        )
        if target is not None:
            key, value = target
            targets[key] = value

    return targets


def _loaded_coordinator(
    hass: HomeAssistant, config_entry_id: str | None
) -> HatchDataUpdateCoordinator | None:
    """Return the coordinator of a loaded Hatch config entry, if it is one."""
    if config_entry_id is None:
        return None
    config_entry = hass.config_entries.async_get_entry(config_entry_id)
    if (
        config_entry is None
        or config_entry.domain != DOMAIN
        or config_entry.state is not ConfigEntryState.LOADED
    ):
        return None
    coordinator: HatchDataUpdateCoordinator = config_entry.runtime_data
    return coordinator


def _alarm_target_from_entity_id(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    entity_id: str,
    *,
    raise_if_not_alarm: bool,
) -> tuple[tuple[str, str], AlarmTarget] | None:
    entry = entity_registry.async_get(entity_id)
    if entry is None or entry.platform != DOMAIN:
        if raise_if_not_alarm:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_an_alarm",
                translation_placeholders={"entity_id": entity_id},
            )
        return None

    # Checked first: an original Restore alarm's unique id also contains the
    # scheduled-routine alarm marker, and would be misread as one.
    alarm_reference = restore_alarm_reference_from_unique_id(
        entry.unique_id,
        RESTORE_ALARM_SERVICE_UNIQUE_ID_SUFFIXES,
    ) or alarm_reference_from_unique_id(
        entry.unique_id,
        ALARM_SERVICE_UNIQUE_ID_SUFFIXES,
    )
    if alarm_reference is None:
        if raise_if_not_alarm:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_an_alarm",
                translation_placeholders={"entity_id": entity_id},
            )
        return None

    thing_name, alarm_id = alarm_reference
    # Each account has its own coordinator: use the one of the entity's entry.
    coordinator = _loaded_coordinator(hass, entry.config_entry_id)
    rest_device = coordinator.rest_device_by_thing_name(thing_name) if coordinator else None
    if coordinator is None or rest_device is None:
        if raise_if_not_alarm:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="alarm_device_not_loaded",
                translation_placeholders={"entity_id": entity_id},
            )
        return None

    return (thing_name, alarm_id), (coordinator, rest_device, alarm_id)
