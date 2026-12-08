"""Set up the whole integration with one device of each kind, and drive it through Home Assistant.

Every platform's setup and every entity's state run against real hatch_rest_api
devices on stub shadow clients; service calls go through Home Assistant's
service layer to the devices' shadow updates.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import Future
from copy import deepcopy
import importlib
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from hatch_rest_api import RestBaby, RestIot, RestMini, RestoreIot, RestoreV5, RestPlus
from hatch_rest_api.const import CUSTOM_COLOR_ID, RIOT_FLAGS_CLOCK_ON
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry

import custom_components
import custom_components.ha_hatch as hatch_integration
from custom_components.ha_hatch import (
    diagnostics,
    hatch_data_update_coordinator as coordinator_module,
    services,
)
from custom_components.ha_hatch.const import CONFIG_FLOW_VERSION, DOMAIN, PLATFORMS

from .conftest import FAKE_AUTH_TOKEN, StubShadowClient, build_device
from .test_coordinator_refresh import _awscrt_connect_type_error, _forget_backoff

EMAIL = "household@example.invalid"

ALARM = {
    "id": 9001,
    "name": "Wake up",
    "active": True,
    "enabled": True,
    "type": "alarm",
    "macAddress": "AA:00:00:00:00:06",
    "startTime": "2026-05-08T06:30:00",
    "endTime": "2026-05-08T07:00:00",
    "daysOfWeek": 62,
    "displayOrder": 1,
}


@pytest.fixture(autouse=True, scope="module")
def restrict_custom_components_path() -> Iterator[None]:
    """Limit ``custom_components`` to this repository's real directory.

    Yields:
        None, while the restricted path is active.
    """
    components_path = str(Path(__file__).parents[1] / "custom_components")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(custom_components, "__path__", [components_path])
        yield


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load this custom integration."""


class FakeScheduledRoutineApi:
    """The Hatch alarm (scheduled routine) API for one Restore 3."""

    def __init__(self) -> None:
        """Start with one alarm."""
        self.alarms = [deepcopy(ALARM)]
        self.calls: list[tuple[str, Any]] = []

    async def scheduled_routines(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Return the alarms."""
        return deepcopy(self.alarms)

    async def update_scheduled_routine_alarm_enabled(
        self, *, alarm: dict[str, Any], enabled: bool, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Record an alarm being turned on or off."""
        self.calls.append(("enabled", enabled))
        self.alarms[0]["enabled"] = enabled
        return deepcopy(self.alarms)

    async def update_scheduled_routine_alarm_wake_time(
        self, *, alarm: dict[str, Any], wake_time: Any, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Record a new wake time."""
        self.calls.append(("wake_time", wake_time))
        return deepcopy(self.alarms)

    async def update_scheduled_routine_alarm_weekdays(
        self, *, alarm: dict[str, Any], weekdays: Any, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Record new repeat days."""
        self.calls.append(("weekdays", list(weekdays)))
        return deepcopy(self.alarms)


class Household:
    """One device of each kind, as get_rest_devices would return them."""

    def __init__(self) -> None:
        """Build and populate the devices."""
        self.clients: dict[str, StubShadowClient] = {}
        self.devices: list[Any] = []
        self.alarm_api = FakeScheduledRoutineApi()

        mini = self._add(RestMini, "mini", {"connected": True, "current": {"playing": "none"}})
        plus = self._add(
            RestPlus,
            "plus",
            {
                "connected": True,
                "isPowered": True,
                "deviceInfo": {"f": "2.0", "b": 80},
                "a": {"t": 3, "v": 32768},
                "c": {"r": 65535, "g": 0, "b": 0, "i": 32768, "R": False, "W": False},
            },
        )
        riot = self._add(
            RestIot,
            "riot",
            {
                "connected": True,
                "deviceInfo": {"f": "3.0", "b": 60, "powerStatus": 3},
                "toddlerLockOn": False,
                "current": {
                    "playing": "remote",
                    "sound": {"id": 10200, "v": 30000},
                    "color": {"id": CUSTOM_COLOR_ID, "r": 0, "g": 65535, "b": 0, "i": 32768},
                },
                "clock": {"i": 32768, "flags": RIOT_FLAGS_CLOCK_ON},
            },
        )
        riot.favorites = [
            {"id": 501, "lineageKey": 501, "displayOrder": 1, "steps": [{"name": "Bedtime"}]}
        ]
        baby = self._add(RestBaby, "baby", {"connected": True, "current": {"playing": "none"}})
        restore_iot = self._add(
            RestoreIot,
            "restoreiot",
            {"connected": True, "current": {"playing": "none"}, "clock": {"i": 32768, "flags": 0}},
        )
        restore_iot.configure_alarm_api(api=MagicMock(), auth_token=FAKE_AUTH_TOKEN, alarms=[])
        v5 = self._add(
            RestoreV5,
            "v5",
            {
                "connected": True,
                "current": {"playing": "none"},
                "clock": {"i": 0x19992666, "flags": RIOT_FLAGS_CLOCK_ON, "turnOffMode": "never"},
            },
        )
        v5.configure_alarm_api(
            api=self.alarm_api, auth_token=FAKE_AUTH_TOKEN, alarms=deepcopy([ALARM])
        )
        del mini, plus, baby

    def _add(self, device_class: type, name: str, state: dict[str, Any]) -> Any:
        index = len(self.devices) + 1
        device, client = build_device(device_class, f"thing-{name}", f"AA:00:00:00:00:0{index}")
        device.device_name = name.capitalize()
        device._update_local_state(state)
        client.published.clear()
        self.clients[name] = client
        self.devices.append(device)
        return device

    async def get_rest_devices(self, **kwargs: Any) -> tuple[Any, Any, list[Any], float]:
        """Return the household like hatch_rest_api.get_rest_devices."""
        disconnected: Future[dict[str, Any]] = Future()
        disconnected.set_result({})
        connection = MagicMock()
        connection.disconnect.return_value = disconnected
        # A new list each login, as hatch_rest_api builds one.
        return MagicMock(), connection, list(self.devices), 4_102_444_800.0  # 2100-01-01


@pytest.fixture
async def loaded(hass: HomeAssistant) -> tuple[MockConfigEntry, Household]:
    """The integration set up with the household."""
    household = Household()
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=EMAIL,
        unique_id=EMAIL,
        version=CONFIG_FLOW_VERSION,
        data={CONF_EMAIL: EMAIL, CONF_PASSWORD: "password"},
    )
    entry.add_to_hass(hass)
    with (
        patch.object(coordinator_module, "get_rest_devices", household.get_rest_devices),
        patch.object(coordinator_module, "async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, household


def _entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, f"no {platform} entity {unique_id}"
    return entity_id


def _first_entity(hass: HomeAssistant, entry: MockConfigEntry, platform: str, prefix: str) -> str:
    return next(
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if registry_entry.domain == platform and registry_entry.unique_id.startswith(prefix)
    )


async def test_every_device_gets_entities(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """The entry loads, every platform adds entities, and each has a state."""
    entry, household = loaded
    assert entry.state is ConfigEntryState.LOADED

    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    platforms = {registry_entry.domain for registry_entry in entries}
    assert {
        "light",
        "media_player",
        "switch",
        "sensor",
        "binary_sensor",
        "time",
        "number",
        "select",
        "scene",
    } <= platforms
    devices_with_entities = {registry_entry.unique_id.split("_")[0] for registry_entry in entries}
    assert {device.thing_name for device in household.devices} <= devices_with_entities
    for registry_entry in entries:
        if registry_entry.disabled_by is None:
            assert hass.states.get(registry_entry.entity_id) is not None, registry_entry.entity_id


async def test_states_reflect_the_devices(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Entity states come from the devices' reported shadows."""
    assert hass.states.get(_entity_id(hass, "light", "thing-plus_light")).state == "on"
    assert hass.states.get(_entity_id(hass, "light", "thing-riot_light")).state == "on"
    assert hass.states.get(_entity_id(hass, "light", "thing-riot_clock")).state == "on"
    assert hass.states.get(_entity_id(hass, "switch", "thing-riot_toddler_lock")).state == "off"


async def test_each_device_is_registered_with_its_own_mac(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Devices whose MACs differ only in the last digit stay separate devices."""
    entry, household = loaded
    device_registry = dr.async_get(hass)
    for device in household.devices:
        registered = device_registry.async_get_device_by_identifier(
            (DOMAIN, device.thing_name), entry.entry_id
        )
        assert registered is not None, device.thing_name
        assert registered.identifiers == {(DOMAIN, device.thing_name)}
        assert registered.connections == {(dr.CONNECTION_NETWORK_MAC, dr.format_mac(device.mac))}


async def test_setup_removes_the_derived_mac_from_existing_devices(hass: HomeAssistant) -> None:
    """A device registered by an earlier version loses its derived "...0" MAC."""
    household = Household()
    plus = next(device for device in household.devices if device.thing_name == "thing-plus")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=EMAIL,
        unique_id=EMAIL,
        version=CONFIG_FLOW_VERSION,
        data={CONF_EMAIL: EMAIL, CONF_PASSWORD: "password"},
    )
    entry.add_to_hass(hass)
    real = (dr.CONNECTION_NETWORK_MAC, dr.format_mac(plus.mac))
    derived = (dr.CONNECTION_NETWORK_MAC, dr.format_mac(f"{plus.mac[:-1]}0"))
    device_registry = dr.async_get(hass)
    existing = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, plus.thing_name)},
        connections={real, derived},
    )

    with (
        patch.object(coordinator_module, "get_rest_devices", household.get_rest_devices),
        patch.object(coordinator_module, "async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    device = device_registry.async_get(existing.id)
    assert device is not None
    assert device.connections == {real}


@pytest.mark.parametrize(
    ("platform", "unique_id", "category"),
    [
        ("binary_sensor", "thing-riot_wifi", EntityCategory.DIAGNOSTIC),
        ("sensor", "thing-plus_battery", EntityCategory.DIAGNOSTIC),
        ("sensor", "thing-riot_charging_status", EntityCategory.DIAGNOSTIC),
        ("switch", "thing-riot_toddler_lock", EntityCategory.CONFIG),
        ("switch", "thing-v5_clock_tap_to_show", EntityCategory.CONFIG),
        ("select", "thing-v5_clock_mode", EntityCategory.CONFIG),
        ("number", "thing-v5_clock_daytime_brightness", EntityCategory.CONFIG),
        ("number", "thing-v5_clock_nighttime_brightness", EntityCategory.CONFIG),
        ("time", "thing-v5_clock_turn_on_at", EntityCategory.CONFIG),
        ("time", "thing-v5_clock_turn_off_at", EntityCategory.CONFIG),
        ("switch", "thing-plus_power_switch", None),
        ("light", "thing-riot_light", None),
    ],
)
async def test_settings_and_diagnostics_have_an_entity_category(
    hass: HomeAssistant,
    loaded: tuple[MockConfigEntry, Household],
    platform: str,
    unique_id: str,
    category: EntityCategory | None,
) -> None:
    """Settings and diagnostics are categorized; the main controls are not."""
    registry_entry = er.async_get(hass).async_get(_entity_id(hass, platform, unique_id))
    assert registry_entry is not None
    assert registry_entry.entity_category is category


async def test_favorite_scenes_are_named_after_their_device(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A favorite scene has an entity name, "<device> <favorite>", and follows a renamed device."""
    entry, _ = loaded
    scene = _first_entity(hass, entry, "scene", "thing-riot")
    registry_entry = er.async_get(hass).async_get(scene)
    assert registry_entry is not None
    assert registry_entry.has_entity_name is True
    assert registry_entry.original_name == "Bedtime"
    assert hass.states.get(scene).attributes["friendly_name"] == "Riot Bedtime"

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier((DOMAIN, "thing-riot"), entry.entry_id)
    assert device is not None
    device_registry.async_update_device(device.id, name_by_user="Nursery")
    await hass.async_block_till_done()

    assert hass.states.get(scene).attributes["friendly_name"] == "Nursery Bedtime"


async def test_entities_are_named_after_their_device(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Names keep the "<device> <entity>" form, and follow a renamed device."""
    entry, _ = loaded
    light = _entity_id(hass, "light", "thing-plus_light")
    assert light == "light.plus_light"
    assert hass.states.get(light).attributes["friendly_name"] == "Plus Light"
    assert (
        hass.states.get(_entity_id(hass, "switch", "thing-plus_power_switch")).attributes[
            "friendly_name"
        ]
        == "Plus Power Switch"
    )
    strings = json.loads(
        (Path(__file__).parents[1] / "custom_components/ha_hatch/strings.json").read_text()
    )
    for registry_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        # A key missing from strings.json would leave the entity with just the device's name.
        if registry_entry.translation_key is not None:
            assert registry_entry.translation_key in strings["entity"][registry_entry.domain], (
                registry_entry.entity_id
            )

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier((DOMAIN, "thing-plus"), entry.entry_id)
    assert device is not None
    device_registry.async_update_device(device.id, name_by_user="Nursery")
    await hass.async_block_till_done()

    assert hass.states.get(light).attributes["friendly_name"] == "Nursery Light"


async def test_service_calls_reach_the_devices(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Home Assistant service calls send the matching shadow updates."""
    _, household = loaded

    await hass.services.async_call(
        "light",
        "turn_off",
        {"entity_id": _entity_id(hass, "light", "thing-riot_light")},
        blocking=True,
    )
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": _entity_id(hass, "switch", "thing-riot_toddler_lock")},
        blocking=True,
    )
    await hass.services.async_call(
        "media_player",
        "volume_set",
        {
            "entity_id": _entity_id(hass, "media_player", "thing-plus_media_player"),
            "volume_level": 0.5,
        },
        blocking=True,
    )
    await hass.services.async_call(
        "scene",
        "turn_on",
        {"entity_id": _first_entity(hass, loaded[0], "scene", "thing-riot")},
        blocking=True,
    )

    riot = household.clients["riot"].published
    assert riot[0]["current"]["color"]["id"] == 9998
    assert riot[1] == {"toddlerLock": {"turnOnMode": "always"}}
    assert riot[2]["current"]["srId"] == 501
    assert household.clients["plus"].published == [{"a": {"v": 32768}}]


async def test_alarm_entities_change_the_alarm(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A Restore 3 alarm can be switched off and have its wake time and days changed."""
    _, household = loaded
    registry = er.async_get(hass)
    alarm_switch = next(
        entry.entity_id
        for entry in er.async_entries_for_config_entry(registry, loaded[0].entry_id)
        if entry.domain == "switch"
        and entry.unique_id.startswith("thing-v5")
        and "alarm" in entry.unique_id
    )
    assert hass.states.get(alarm_switch).state == "on"

    await hass.services.async_call("switch", "turn_off", {"entity_id": alarm_switch}, blocking=True)
    await hass.services.async_call(
        DOMAIN,
        "set_alarm_weekdays",
        {"entity_id": alarm_switch, "weekdays": ["monday", "friday"]},
        blocking=True,
    )

    assert ("enabled", False) in household.alarm_api.calls
    assert ("weekdays", ["monday", "friday"]) in household.alarm_api.calls


async def test_diagnostics_cover_every_device(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Diagnostics list each device's state, with the account redacted."""
    entry, household = loaded
    data = await diagnostics.async_get_config_entry_diagnostics(hass, entry)

    assert data["entry"]["data"][CONF_EMAIL] == "**REDACTED**"
    assert data["entry"]["data"][CONF_PASSWORD] == "**REDACTED**"
    for device in household.devices:
        assert device.thing_name in data


async def test_unload_releases_the_devices(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Unloading the entry unloads every platform."""
    entry, _ = loaded
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_two_accounts_keep_their_own_devices(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A second Hatch account gets its own coordinator; unloading it leaves the first."""
    first_entry, household = loaded
    other_email = "grandparents@example.invalid"
    other_mini, _ = build_device(RestMini, "thing-other-mini", "AA:00:00:00:00:99")
    other_mini.device_name = "Grandparents"
    other_mini._update_local_state({"connected": True, "current": {"playing": "none"}})

    async def get_rest_devices(**kwargs: Any) -> tuple[Any, Any, list[Any], float]:
        session, connection, devices, expires = await household.get_rest_devices(**kwargs)
        if kwargs["email"] == other_email:
            devices = [other_mini]
        return session, connection, devices, expires

    second_entry = MockConfigEntry(
        domain=DOMAIN,
        title=other_email,
        unique_id=other_email,
        version=CONFIG_FLOW_VERSION,
        data={CONF_EMAIL: other_email, CONF_PASSWORD: "password"},
    )
    second_entry.add_to_hass(hass)
    with (
        patch.object(coordinator_module, "get_rest_devices", get_rest_devices),
        patch.object(coordinator_module, "async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(second_entry.entry_id)
        await hass.async_block_till_done()

    assert first_entry.runtime_data is not second_entry.runtime_data
    assert first_entry.runtime_data.rest_devices == household.devices
    assert second_entry.runtime_data.rest_devices == [other_mini]
    first_entity = _first_entity(hass, first_entry, "media_player", "thing-mini")
    second_entity = _first_entity(hass, second_entry, "media_player", "thing-other-mini")

    assert await hass.config_entries.async_unload(second_entry.entry_id)
    await hass.async_block_till_done()

    assert first_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(first_entity).state != "unavailable"
    assert hass.states.get(second_entity).state == "unavailable"


@pytest.mark.parametrize("platform", [platform.value for platform in PLATFORMS])
def test_platforms_do_not_limit_parallel_updates(platform: str) -> None:
    """Every platform sets PARALLEL_UPDATES = 0, as coordinator-based platforms should."""
    module = importlib.import_module(f"custom_components.ha_hatch.{platform}")
    assert module.PARALLEL_UPDATES == 0


# ---- devices added to and removed from the account ------------------------------


async def _log_in_again(entry: MockConfigEntry, household: Household) -> None:
    """Run the coordinator's next login, which rebuilds the account's devices."""
    with (
        patch.object(coordinator_module, "get_rest_devices", household.get_rest_devices),
        patch.object(coordinator_module, "async_get_clientsession"),
    ):
        await entry.runtime_data.async_refresh()
    await entry.runtime_data.hass.async_block_till_done()


def _device(hass: HomeAssistant, entry: MockConfigEntry, thing_name: str) -> dr.DeviceEntry | None:
    return dr.async_get(hass).async_get_device_by_identifier((DOMAIN, thing_name), entry.entry_id)


async def test_a_device_added_to_the_account_gets_entities_at_the_next_login(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A device added in the Hatch app appears without reloading the integration."""
    entry, household = loaded
    household._add(RestMini, "nursery", {"connected": True, "current": {"playing": "none"}})
    assert (
        er.async_get(hass).async_get_entity_id("media_player", DOMAIN, "thing-nursery_media_player")
        is None
    )

    await _log_in_again(entry, household)

    media_player = _entity_id(hass, "media_player", "thing-nursery_media_player")
    assert hass.states.get(media_player) is not None
    assert hass.states.get(_entity_id(hass, "binary_sensor", "thing-nursery_wifi")) is not None
    # The other devices' entities were not added twice.
    assert hass.states.get(_entity_id(hass, "light", "thing-plus_light")).state == "on"


async def test_a_device_removed_from_the_account_is_removed(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A device no longer on the account is removed, with its entities."""
    entry, household = loaded
    plus_light = _entity_id(hass, "light", "thing-plus_light")
    household.devices = [
        device for device in household.devices if device.thing_name != "thing-plus"
    ]

    await _log_in_again(entry, household)

    assert _device(hass, entry, "thing-plus") is None
    assert er.async_get(hass).async_get(plus_light) is None
    assert hass.states.get(plus_light) is None
    assert _device(hass, entry, "thing-riot") is not None


async def test_a_device_that_comes_back_gets_its_entities_again(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A device removed from the account and then added back gets new entities."""
    entry, household = loaded
    plus = next(device for device in household.devices if device.thing_name == "thing-plus")
    household.devices.remove(plus)
    await _log_in_again(entry, household)
    household.devices.append(plus)

    await _log_in_again(entry, household)

    assert hass.states.get(_entity_id(hass, "light", "thing-plus_light")) is not None


async def test_an_empty_device_list_removes_nothing(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A login that lists no devices at all is taken as a bad response, not an empty account."""
    entry, household = loaded
    devices = household.devices
    household.devices = []

    await _log_in_again(entry, household)

    for device in devices:
        assert _device(hass, entry, device.thing_name) is not None, device.thing_name


async def test_only_a_device_no_longer_on_the_account_can_be_deleted(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Deleting a device from its page is allowed once Hatch no longer lists it."""
    entry, _ = loaded
    current = _device(hass, entry, "thing-plus")
    assert current is not None
    gone = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "thing-sold")}
    )

    assert await hatch_integration.async_remove_config_entry_device(hass, entry, current) is False
    assert await hatch_integration.async_remove_config_entry_device(hass, entry, gone) is True


# ---- more service calls ----------------------------------------------------------


async def test_power_and_toddler_lock_switches(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """The Rest+ power switch and the toddler lock switch both ways."""
    _, household = loaded
    power = _entity_id(hass, "switch", "thing-plus_power_switch")
    lock = _entity_id(hass, "switch", "thing-riot_toddler_lock")

    for service in ("turn_off", "turn_on"):
        await hass.services.async_call("switch", service, {"entity_id": power}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {"entity_id": lock}, blocking=True)

    assert household.clients["plus"].published == [{"isPowered": False}, {"isPowered": True}]
    assert household.clients["riot"].published == [{"toddlerLock": {"turnOnMode": "never"}}]


async def test_rest_baby_has_toddler_lock_not_power_switch(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Rest Baby exposes toddler lock, not power switch (it has no set_on command)."""
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("switch", DOMAIN, "thing-baby_toddler_lock") is not None
    assert registry.async_get_entity_id("switch", DOMAIN, "thing-baby_power_switch") is None


async def test_rest_baby_removes_stale_power_switch_on_setup(hass: HomeAssistant) -> None:
    """An existing Rest Baby power switch entry is removed from the registry on setup."""
    household = Household()
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=EMAIL,
        unique_id=EMAIL,
        version=CONFIG_FLOW_VERSION,
        data={CONF_EMAIL: EMAIL, CONF_PASSWORD: "password"},
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create("switch", DOMAIN, "thing-baby_power_switch", config_entry=entry)
    assert registry.async_get_entity_id("switch", DOMAIN, "thing-baby_power_switch") is not None

    with (
        patch.object(coordinator_module, "get_rest_devices", household.get_rest_devices),
        patch.object(coordinator_module, "async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert registry.async_get_entity_id("switch", DOMAIN, "thing-baby_power_switch") is None
    assert registry.async_get_entity_id("switch", DOMAIN, "thing-plus_power_switch") is not None


def _alarm_entity(hass: HomeAssistant, entry: MockConfigEntry, platform: str, suffix: str) -> str:
    return next(
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if registry_entry.domain == platform
        and registry_entry.unique_id == f"thing-v5_alarm_{ALARM['id']}{suffix}"
    )


async def test_alarm_switch_on_and_wake_time(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """A Restore 3 alarm can be switched on and given a new wake time."""
    entry, household = loaded
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": _alarm_entity(hass, entry, "switch", "_switch")},
        blocking=True,
    )
    await hass.services.async_call(
        "time",
        "set_value",
        {"entity_id": _alarm_entity(hass, entry, "time", "_wake_time"), "time": "07:15:00"},
        blocking=True,
    )

    assert ("enabled", True) in household.alarm_api.calls
    assert any(call[0] == "wake_time" for call in household.alarm_api.calls)


async def test_alarm_entities_follow_a_renamed_then_deleted_alarm(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Refreshing alarms renames the alarm's entities, then removes them once it is gone."""
    entry, household = loaded
    entities = {
        platform: _alarm_entity(hass, entry, platform, suffix)
        for platform, suffix in (
            ("switch", "_switch"),
            ("time", "_wake_time"),
            ("sensor", "_repeat"),
        )
    }
    coordinator = entry.runtime_data

    household.alarm_api.alarms[0]["name"] = "School"
    await coordinator.async_refresh_alarms()
    await hass.async_block_till_done()

    assert hass.states.get(entities["switch"]).attributes["friendly_name"] == "V5 School Alarm"
    assert (
        hass.states.get(entities["time"]).attributes["friendly_name"] == "V5 School Alarm Wake Time"
    )
    assert (
        hass.states.get(entities["sensor"]).attributes["friendly_name"] == "V5 School Alarm Repeat"
    )

    household.alarm_api.alarms.clear()
    await coordinator.async_refresh_alarms()
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    for entity_id in entities.values():
        assert hass.states.get(entity_id) is None, entity_id
        assert registry.async_get(entity_id) is None, entity_id


@pytest.fixture
def alarm_service(hass: HomeAssistant) -> Any:
    """Call set_alarm_weekdays and wait for it."""

    async def call(target: dict[str, Any], weekdays: Any = ("monday",)) -> None:
        await hass.services.async_call(
            DOMAIN, "set_alarm_weekdays", {**target, "weekdays": list(weekdays)}, blocking=True
        )

    return call


async def test_weekdays_service_reaches_alarms_through_their_device(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household], alarm_service: Any
) -> None:
    """Targeting the device sets its alarms' days; its other entities are ignored."""
    entry, household = loaded
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "thing-v5"), entry.entry_id)
    assert device is not None

    await alarm_service({"device_id": device.id}, ["saturday"])

    assert household.alarm_api.calls == [("weekdays", ["saturday"])]


async def test_weekdays_service_rejects_bad_targets_and_days(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household], alarm_service: Any
) -> None:
    """Unknown days, devices without alarms and entities that aren't alarms are refused."""
    entry, household = loaded
    alarm = {"entity_id": _alarm_entity(hass, entry, "switch", "_switch")}
    registry = er.async_get(hass)
    other_integration = registry.async_get_or_create("switch", "other", "not-hatch").entity_id
    plus = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "thing-plus"), entry.entry_id)
    assert plus is not None

    with pytest.raises(probatio.Invalid):
        await alarm_service(alarm, ["someday"])
    with pytest.raises(ServiceValidationError, match="Target at least one Hatch alarm"):
        await alarm_service({"device_id": plus.id})
    with pytest.raises(ServiceValidationError, match="is not a Hatch alarm entity"):
        await alarm_service({"entity_id": _entity_id(hass, "light", "thing-plus_light")})
    with pytest.raises(ServiceValidationError, match="is not a Hatch alarm entity"):
        await alarm_service({"entity_id": other_integration})

    assert household.alarm_api.calls == []


async def test_services_are_registered_once(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """Registering the services again leaves the existing ones in place."""
    service = hass.services.async_services()[DOMAIN]["set_alarm_weekdays"]
    services.async_register_services(hass)
    assert hass.services.async_services()[DOMAIN]["set_alarm_weekdays"] is service


async def test_an_awscrt_mismatch_raises_a_repair_issue_until_a_login_works(
    hass: HomeAssistant, loaded: tuple[MockConfigEntry, Household]
) -> None:
    """The mismatch shows a repair issue, which the next successful login clears."""
    entry, household = loaded
    issues = ir.async_get(hass)
    try:
        with (
            patch.object(
                coordinator_module,
                "get_rest_devices",
                AsyncMock(side_effect=_awscrt_connect_type_error()),
            ),
            patch.object(coordinator_module, "async_get_clientsession"),
        ):
            await entry.runtime_data.async_refresh()

        issue = issues.async_get_issue(DOMAIN, "awscrt_version_mismatch")
        assert issue is not None
        assert issue.translation_key == "awscrt_version_mismatch"
        assert issue.severity is ir.IssueSeverity.ERROR

        _forget_backoff(EMAIL)
        await _log_in_again(entry, household)

        assert issues.async_get_issue(DOMAIN, "awscrt_version_mismatch") is None
    finally:
        _forget_backoff(EMAIL)
