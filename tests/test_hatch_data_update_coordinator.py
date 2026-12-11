"""Tests for the coordinator's original Restore alarm slots."""

from __future__ import annotations

from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch

from hatch_rest_api import RestIot, RestoreV5
from hatch_rest_api.errors import RateError
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest

from custom_components.ha_hatch import hatch_data_update_coordinator as coordinator_module
from custom_components.ha_hatch.favorite_slots import FavoriteSlots
from custom_components.ha_hatch.hatch_data_update_coordinator import (
    FAVORITE_SLOTS_SAVE_DELAY,
    RATE_LIMIT_RETRY_INTERVAL,
    RESTORE_ALARM_SLOTS_SAVE_DELAY,
    HatchDataUpdateCoordinator,
    favorite_slots_store_key,
    restore_alarm_slots_store_key,
)

from .conftest import RESTORE_THING, RestoreFixture, build_device, build_restore


def test_store_key_is_per_entry() -> None:
    """Each config entry stores its slots under its own key."""
    assert restore_alarm_slots_store_key("entry-1") == "ha_hatch.restore_alarm_slots.entry-1"


async def test_load_reads_the_saved_slots() -> None:
    """Saved slots are loaded from the entry's store."""
    store = MagicMock()
    store.async_load = AsyncMock(
        return_value={RESTORE_THING: {"1002": {"number": 1, "alarm_id": 5000}}}
    )
    coordinator = SimpleNamespace(hass=MagicMock(), config_entry=SimpleNamespace(entry_id="e1"))

    with patch.object(coordinator_module, "Store", return_value=store) as store_class:
        await HatchDataUpdateCoordinator.async_load_restore_alarm_slots(coordinator)

    assert store_class.call_args.args[2] == "ha_hatch.restore_alarm_slots.e1"
    assert coordinator.restore_alarm_slots.alarm_id(RESTORE_THING, "1002") == 5000


async def test_load_without_an_entry_keeps_slots_in_memory() -> None:
    """Without a config entry nothing is loaded or stored."""
    coordinator = SimpleNamespace(config_entry=None, _restore_alarm_slots_store=None)

    with patch.object(coordinator_module, "Store") as store_class:
        await HatchDataUpdateCoordinator.async_load_restore_alarm_slots(coordinator)

    store_class.assert_not_called()


def test_favorite_store_key_is_per_entry() -> None:
    """Each config entry stores its favorite slots under its own key."""
    assert favorite_slots_store_key("entry-1") == "ha_hatch.favorite_slots.entry-1"


async def test_load_reads_the_saved_favorite_slots() -> None:
    """Saved favorite slots are loaded from the entry's store."""
    store = MagicMock()
    store.async_load = AsyncMock(
        return_value={"thing": {"Ocean-1": {"favorite_id": 2, "name": "Ocean", "order": 0}}}
    )
    coordinator = SimpleNamespace(hass=MagicMock(), config_entry=SimpleNamespace(entry_id="e1"))

    with patch.object(coordinator_module, "Store", return_value=store) as store_class:
        await HatchDataUpdateCoordinator.async_load_favorite_slots(
            cast("HatchDataUpdateCoordinator", coordinator)
        )

    assert store_class.call_args.args[2] == "ha_hatch.favorite_slots.e1"
    assert coordinator.favorite_slots.name("thing", "Ocean-1") == "Ocean"


async def test_load_favorite_slots_without_an_entry_keeps_them_in_memory() -> None:
    """Without a config entry no favorite slots are loaded or stored."""
    coordinator = SimpleNamespace(config_entry=None, _favorite_slots_store=None)

    with patch.object(coordinator_module, "Store") as store_class:
        await HatchDataUpdateCoordinator.async_load_favorite_slots(
            cast("HatchDataUpdateCoordinator", coordinator)
        )

    store_class.assert_not_called()


def _favorite_coordinator(store: MagicMock | None) -> HatchDataUpdateCoordinator:
    """Build a stand-in coordinator for the favorite slot methods.

    Args:
        store: The favorite slots store, or None before loading.

    Returns:
        The coordinator.
    """
    return cast(
        "HatchDataUpdateCoordinator",
        SimpleNamespace(favorite_slots=FavoriteSlots(), _favorite_slots_store=store),
    )


@pytest.mark.parametrize("favorites", [None, "not a list"])
def test_favorites_by_slot_ignores_devices_without_favorites(favorites: object) -> None:
    """A device without a favorites list has no favorite slots."""
    coordinator = _favorite_coordinator(MagicMock())
    device = SimpleNamespace(thing_name="thing", favorites=favorites)

    assert HatchDataUpdateCoordinator.favorites_by_slot(coordinator, device) == {}
    cast("MagicMock", coordinator._favorite_slots_store).async_delay_save.assert_not_called()


@pytest.mark.parametrize("loaded", [True, False])
def test_favorites_by_slot_saves_only_changes(loaded: bool) -> None:
    """Changed favorite slots are queued for saving once loaded; unchanged ones are not."""
    store = MagicMock() if loaded else None
    coordinator = _favorite_coordinator(store)
    favorite = {"id": 7, "steps": [{"name": "Ocean"}]}
    device = SimpleNamespace(thing_name="thing", favorites=[favorite])

    assert HatchDataUpdateCoordinator.favorites_by_slot(coordinator, device) == {
        "Ocean-7": favorite
    }
    HatchDataUpdateCoordinator.favorites_by_slot(coordinator, device)

    if store is not None:
        store.async_delay_save.assert_called_once()
        assert store.async_delay_save.call_args.args[1] == FAVORITE_SLOTS_SAVE_DELAY


def test_new_slots_are_saved(restore: RestoreFixture) -> None:
    """Slots that change are queued for saving."""
    store = MagicMock()
    restore.coordinator._restore_alarm_slots_store = store

    restore.coordinator.restore_alarms_by_slot(restore.device)

    store.async_delay_save.assert_called_once()
    assert store.async_delay_save.call_args.args[1] == RESTORE_ALARM_SLOTS_SAVE_DELAY


def test_no_slots_until_the_alarms_load() -> None:
    """A device whose alarms have not loaded has no slots yet."""
    restore = build_restore(alarms_loaded=False)
    assert restore.coordinator.restore_alarms_by_slot(restore.device) == {}
    assert restore.coordinator.restore_alarm(None, "1002") is None


async def test_an_empty_slot_cannot_be_changed(restore: RestoreFixture) -> None:
    """Changing an alarm in an empty slot fails."""
    with pytest.raises(ValueError):
        await restore.coordinator.async_set_restore_alarm_enabled(restore.device, "404", True)


async def test_unsubscribe_releases_every_shadow_subscription_without_an_executor() -> None:
    """Teardown awaits async_unsubscribe on each device, with no executor job."""
    first, first_client = build_device(RestIot, "thing-1", "AA:BB:CC:DD:EE:01")
    second, second_client = build_device(RestoreV5, "thing-2", "AA:BB:CC:DD:EE:02")
    # No hass: an executor job would fail here.
    coordinator = cast("HatchDataUpdateCoordinator", SimpleNamespace(rest_devices=[first, second]))

    await HatchDataUpdateCoordinator._async_unsubscribe_shadows(coordinator)

    assert sorted(first_client.unsubscribed) == ["get-topic", "update-topic"]
    assert sorted(second_client.unsubscribed) == ["get-topic", "update-topic"]


async def test_unsubscribe_that_never_completes_is_cut_off() -> None:
    """An UNSUBACK that never arrives does not hold up the reconnect."""
    device, client = build_device(RestIot, "thing-1", "AA:BB:CC:DD:EE:01")
    client.unsubscribe = MagicMock(return_value=Future())  # type: ignore[method-assign]
    coordinator = cast("HatchDataUpdateCoordinator", SimpleNamespace(rest_devices=[device]))

    with patch.object(coordinator_module, "MQTT_UNSUBSCRIBE_TIMEOUT", 0.01):
        await HatchDataUpdateCoordinator._async_unsubscribe_shadows(coordinator)

    assert client.unsubscribe.call_count >= 1


def _update_coordinator(email: str) -> HatchDataUpdateCoordinator:
    """A coordinator with just what ``_async_update_data`` reads."""
    coordinator = HatchDataUpdateCoordinator.__new__(HatchDataUpdateCoordinator)
    coordinator.email = email
    coordinator.password = "hunter2"
    coordinator.hass = MagicMock()
    coordinator.rest_devices = []
    coordinator.mqtt_connection = None
    coordinator.expiration_time = None
    coordinator._alarm_refresh_callbacks = []
    coordinator.update_interval = None
    return coordinator


def _forget_backoff(email: str) -> None:
    for state in (
        HatchDataUpdateCoordinator._retry_backoff_until,
        HatchDataUpdateCoordinator._retry_backoff_attempts,
        HatchDataUpdateCoordinator._retry_backoff_reasons,
    ):
        state.pop(email, None)


async def test_setup_turns_off_the_librarys_rate_limit_retries() -> None:
    """get_rest_devices is asked not to retry, leaving rate limits to the coordinator."""
    email = "no-library-retries@example.invalid"
    coordinator = _update_coordinator(email)
    expires = (datetime.now(UTC) + timedelta(hours=1)).timestamp()
    get_rest_devices = AsyncMock(return_value=(MagicMock(), MagicMock(), [], expires))
    try:
        with (
            patch.object(coordinator_module, "get_rest_devices", get_rest_devices),
            patch.object(coordinator_module, "async_get_clientsession", MagicMock()),
        ):
            assert await coordinator._async_update_data() == []
    finally:
        _forget_backoff(email)

    assert get_rest_devices.await_args.kwargs["rate_limit_retries"] == 0


async def test_mqtt_callbacks_accept_the_keyword_arguments_awscrt_passes() -> None:
    """The interrupted and resumed callbacks tolerate awscrt's keyword arguments."""
    email = "mqtt-callbacks@example.invalid"
    coordinator = _update_coordinator(email)
    expires = (datetime.now(UTC) + timedelta(hours=1)).timestamp()
    get_rest_devices = AsyncMock(return_value=(MagicMock(), MagicMock(), [], expires))
    try:
        with (
            patch.object(coordinator_module, "get_rest_devices", get_rest_devices),
            patch.object(coordinator_module, "async_get_clientsession", MagicMock()),
        ):
            await coordinator._async_update_data()
    finally:
        _forget_backoff(email)

    on_interrupted = get_rest_devices.await_args.kwargs["on_connection_interrupted"]
    on_resumed = get_rest_devices.await_args.kwargs["on_connection_resumed"]

    # awscrt.mqtt calls these with keyword arguments only.
    on_interrupted(connection=MagicMock(), error=Exception("connection dropped"))
    on_resumed(connection=MagicMock(), return_code=0, session_present=False)


async def test_rate_limit_backs_off_in_the_coordinator() -> None:
    """A RateError goes straight to the coordinator's 15 minute backoff, which then doubles."""
    email = "rate-limited@example.invalid"
    coordinator = _update_coordinator(email)
    get_rest_devices = AsyncMock(side_effect=RateError("API rate limit exceeded."))
    try:
        with (
            patch.object(coordinator_module, "get_rest_devices", get_rest_devices),
            patch.object(coordinator_module, "async_get_clientsession", MagicMock()),
        ):
            with pytest.raises(UpdateFailed):
                await coordinator._async_update_data()
            assert coordinator.update_interval == RATE_LIMIT_RETRY_INTERVAL

            # A second attempt within the backoff does not call Hatch at all.
            with pytest.raises(UpdateFailed) as backing_off:
                await coordinator._async_update_data()
            assert backing_off.value.translation_key == "retry_backoff"
            assert get_rest_devices.await_count == 1

            # Once it has passed, another rate limit doubles the wait.
            HatchDataUpdateCoordinator._retry_backoff_until[email] = datetime.now(UTC)
            with pytest.raises(UpdateFailed):
                await coordinator._async_update_data()
            assert coordinator.update_interval == RATE_LIMIT_RETRY_INTERVAL * 2
    finally:
        _forget_backoff(email)


def _disconnecting_coordinator(future: Future[dict[str, object]]) -> SimpleNamespace:
    """A stand-in coordinator whose MQTT connection's disconnect() returns ``future``.

    It has no ``hass``, so the disconnect cannot be using an executor job.
    """
    connection = MagicMock()
    connection.disconnect.return_value = future
    return SimpleNamespace(mqtt_connection=connection)


async def test_disconnect_awaits_the_future_without_an_executor() -> None:
    """The MQTT disconnect is awaited directly and the connection is dropped."""
    done: Future[dict[str, object]] = Future()
    done.set_result({})
    coordinator = _disconnecting_coordinator(done)
    connection = coordinator.mqtt_connection

    await HatchDataUpdateCoordinator._async_disconnect_mqtt(
        cast("HatchDataUpdateCoordinator", coordinator)
    )

    connection.disconnect.assert_called_once_with()
    assert coordinator.mqtt_connection is None


async def test_disconnect_that_never_completes_is_cut_off_and_left_uncancelled() -> None:
    """A disconnect that never resolves times out without cancelling awscrt's future.

    awscrt completes the future later from its own thread; set_result() on a
    cancelled future would raise InvalidStateError there.
    """
    never: Future[dict[str, object]] = Future()
    coordinator = _disconnecting_coordinator(never)

    with patch.object(coordinator_module, "MQTT_DISCONNECT_TIMEOUT", 0.01):
        await HatchDataUpdateCoordinator._async_disconnect_mqtt(
            cast("HatchDataUpdateCoordinator", coordinator)
        )

    assert coordinator.mqtt_connection is None
    assert not never.cancelled()
    never.set_result({})  # what awscrt does later; must not raise


async def test_failed_disconnect_is_logged_not_raised(caplog: pytest.LogCaptureFixture) -> None:
    """A disconnect that fails is logged, and the reconnect carries on."""
    failed: Future[dict[str, object]] = Future()
    failed.set_exception(RuntimeError("socket closed"))
    coordinator = _disconnecting_coordinator(failed)

    await HatchDataUpdateCoordinator._async_disconnect_mqtt(
        cast("HatchDataUpdateCoordinator", coordinator)
    )

    assert coordinator.mqtt_connection is None
    assert "disconnect failed" in caplog.text


async def test_disconnect_without_a_connection_does_nothing() -> None:
    """With no connection there is nothing to disconnect."""
    coordinator = SimpleNamespace(mqtt_connection=None)
    await HatchDataUpdateCoordinator._async_disconnect_mqtt(
        cast("HatchDataUpdateCoordinator", coordinator)
    )
    assert coordinator.mqtt_connection is None
