"""Time platform for Hatch devices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
import logging
from typing import Any

from hatch_rest_api import RestDevice, Restore, RestoreIot, RestoreV5
from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alarm import (
    alarm_base_names,
    alarm_by_id,
    alarm_repeat_attributes,
    alarm_unique_id,
    alarm_unique_id_prefix,
    alarm_wake_time,
    remove_stale_alarm_entities,
    scheduled_alarm_devices,
    update_alarm_entity_names,
)
from .commands import translate_command_errors
from .hatch_data_update_coordinator import HatchConfigEntry, HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity, async_add_device_entities
from .restore_entities import RestoreAlarmTime, RestoreClockTime, async_setup_restore_alarm_entities

_LOGGER = logging.getLogger(__name__)
# The coordinator does the updating; commands need no limit.
PARALLEL_UPDATES = 0
ALARM_WAKE_TIME_UNIQUE_ID_SUFFIX = "_wake_time"


# The Hatch app exposes a single clock start time and a single end time, but the
# device shadow stores each as a pair (display on/off + brightness bright/dim).
# Mirror the app: one entity per pair; the library setter writes both shadow keys.
@dataclass(frozen=True, kw_only=True)
class ClockScheduleTime:
    """A Restore 2/3 clock schedule time: how to read and set it."""

    entity_type: str
    icon: str
    value: Callable[[RestoreV5], str | None]
    setter: Callable[[RestoreV5], Callable[[time], None]]


CLOCK_SCHEDULE_TIMES = (
    ClockScheduleTime(
        entity_type="Clock Turn On At",
        icon="mdi:clock-start",
        value=lambda device: device.clock_turn_on_at,
        setter=lambda device: device.set_clock_turn_on_at,
    ),
    ClockScheduleTime(
        entity_type="Clock Turn Off At",
        icon="mdi:clock-end",
        value=lambda device: device.clock_turn_off_at,
        setter=lambda device: device.set_clock_turn_off_at,
    ),
)


def _parse_clock_time(value: str | None) -> time | None:
    """Parse a shadow clock time string ("HH:MM" or "HH:MM:SS") to a time."""
    if not value:
        return None
    parts = value.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(parts[2]) if len(parts) > 2 else 0
        return time(hour, minute, second)
    except ValueError, IndexError:
        return None


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HatchConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the platform from a config entry."""
    coordinator = config_entry.runtime_data

    def entities_for_device(rest_device: RestDevice) -> list[TimeEntity]:
        clock_entities: list[TimeEntity] = []
        # RestoreV4 subclasses RestoreV5, so this covers both.
        if isinstance(rest_device, RestoreV5):
            clock_entities.extend(
                HatchClockScheduleTime(
                    coordinator=coordinator,
                    thing_name=rest_device.thing_name,
                    schedule_time=schedule_time,
                )
                for schedule_time in CLOCK_SCHEDULE_TIMES
            )
        if isinstance(rest_device, Restore):
            clock_entities.extend(
                RestoreClockTime(
                    coordinator=coordinator, thing_name=rest_device.thing_name, turn_on=turn_on
                )
                for turn_on in (True, False)
            )
        return clock_entities

    async_add_device_entities(config_entry, async_add_entities, entities_for_device)
    await async_setup_restore_alarm_entities(
        hass, config_entry, coordinator, async_add_entities, RestoreAlarmTime, "time"
    )

    alarm_entities_by_unique_id: dict[str, HatchAlarmWakeTime] = {}

    async def async_reconcile_alarm_entities() -> None:
        new_alarm_entities = []
        current_alarm_unique_ids = set()
        current_alarm_names = {}
        authoritative_alarm_unique_id_prefixes = set()
        for rest_device in scheduled_alarm_devices(coordinator.rest_devices):
            if rest_device.alarms_loaded:
                authoritative_alarm_unique_id_prefixes.add(
                    alarm_unique_id_prefix(rest_device.thing_name)
                )
            for alarm_id, alarm_name in alarm_base_names(rest_device.alarms):
                unique_id = alarm_unique_id(
                    rest_device.thing_name,
                    alarm_id,
                    ALARM_WAKE_TIME_UNIQUE_ID_SUFFIX,
                )
                wake_time_name = f"{alarm_name} Wake Time"
                current_alarm_unique_ids.add(unique_id)
                current_alarm_names[unique_id] = wake_time_name
                if alarm_entity := alarm_entities_by_unique_id.get(unique_id):
                    alarm_entity.update_alarm_name(wake_time_name)
                    continue

                alarm_entity = HatchAlarmWakeTime(
                    coordinator=coordinator,
                    thing_name=rest_device.thing_name,
                    alarm_id=alarm_id,
                    alarm_name=wake_time_name,
                    unique_id=unique_id,
                )
                alarm_entities_by_unique_id[unique_id] = alarm_entity
                new_alarm_entities.append(alarm_entity)

        for unique_id in set(alarm_entities_by_unique_id) - current_alarm_unique_ids:
            alarm_entity = alarm_entities_by_unique_id.pop(unique_id)
            await alarm_entity.async_remove(force_remove=True)

        remove_stale_alarm_entities(
            hass=hass,
            config_entry=config_entry,
            domain="time",
            current_alarm_unique_ids=current_alarm_unique_ids,
            authoritative_alarm_unique_id_prefixes=authoritative_alarm_unique_id_prefixes,
            unique_id_suffix=ALARM_WAKE_TIME_UNIQUE_ID_SUFFIX,
        )
        update_alarm_entity_names(
            hass=hass,
            config_entry=config_entry,
            domain="time",
            current_alarm_names=current_alarm_names,
        )
        if new_alarm_entities:
            async_add_entities(new_alarm_entities)

    await async_reconcile_alarm_entities()
    config_entry.async_on_unload(
        coordinator.async_add_alarm_refresh_callback(async_reconcile_alarm_entities)
    )


class HatchClockScheduleTime(HatchEntity[RestoreV5], TimeEntity):
    """Hatch clock schedule time."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: HatchDataUpdateCoordinator,
        thing_name: str,
        schedule_time: ClockScheduleTime,
    ) -> None:
        """Initialize the hatch clock schedule time."""
        self._schedule_time = schedule_time
        self._attr_icon = schedule_time.icon
        super().__init__(
            coordinator=coordinator,
            thing_name=thing_name,
            entity_type=schedule_time.entity_type,
        )

    @property
    def native_value(self) -> time | None:
        """Return the native value."""
        return _parse_clock_time(self._schedule_time.value(self.rest_device))

    @translate_command_errors
    async def async_set_value(self, value: time) -> None:
        """Set the value."""
        await self.rest_device.async_command(self._schedule_time.setter(self.rest_device), value)


class HatchAlarmWakeTime(HatchEntity[RestoreIot | RestoreV5], TimeEntity):
    """Hatch alarm wake time."""

    entity_description = TimeEntityDescription(
        key="alarm-wake-time",
        icon="mdi:alarm",
    )

    def __init__(
        self,
        coordinator: HatchDataUpdateCoordinator,
        thing_name: str,
        alarm_id: int | str,
        alarm_name: str,
        unique_id: str,
    ) -> None:
        """Initialize the hatch alarm wake time."""
        self._alarm_id = alarm_id
        super().__init__(
            coordinator=coordinator,
            thing_name=thing_name,
            entity_type="Alarm",
        )
        self._attr_unique_id = unique_id
        # Named after the alarm in the Hatch app, not translated.
        self._attr_translation_key = None
        self._attr_name = alarm_name

    def update_alarm_name(self, alarm_name: str) -> None:
        """Update the alarm entity name."""
        if self._attr_name == alarm_name:
            return
        self._attr_name = alarm_name
        if self.hass is not None:
            self.schedule_update_ha_state()

    @property
    def available(self) -> bool:
        """Return whether the entity is available."""
        return self._alarm is not None

    @property
    def native_value(self) -> time | None:
        """Return the native value."""
        return alarm_wake_time(self._alarm)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return alarm_repeat_attributes(self._alarm)

    @translate_command_errors
    async def async_set_value(self, value: time) -> None:
        """Set the value."""
        await self.rest_device.set_alarm_wake_time(self._alarm_id, value)
        self.schedule_update_ha_state()

    @property
    def _alarm(self) -> dict[str, Any] | None:
        return alarm_by_id(self.rest_device, self._alarm_id)
