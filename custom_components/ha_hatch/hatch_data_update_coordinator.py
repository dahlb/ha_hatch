"""Data update coordinator for Hatch devices."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime, time, timedelta
from inspect import isawaitable
from logging import Logger, getLogger
import traceback
from typing import Any, ClassVar, Final

from hatch_rest_api import RestDevice, Restore, get_rest_devices
from hatch_rest_api.errors import AuthError, RateError
from hatch_rest_api.shadow_client_subscriber import ShadowClientSubscriberMixin
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .alarm import scheduled_alarm_devices
from .const import DOMAIN
from .favorite_slots import FavoriteSlots
from .restore_alarm_slots import RestoreAlarmSlots

_LOGGER: Logger = getLogger(__name__)

ALARM_REFRESH_INTERVAL: Final = timedelta(minutes=10)
MQTT_DISCONNECT_TIMEOUT: Final = 10
MQTT_UNSUBSCRIBE_TIMEOUT: Final = 10
DEFAULT_RETRY_INTERVAL: Final = timedelta(minutes=1)
RATE_LIMIT_RETRY_INTERVAL: Final = timedelta(minutes=15)
MAX_RATE_LIMIT_RETRY_INTERVAL: Final = timedelta(hours=6)
AWSCRT_MISMATCH_RETRY_INTERVAL: Final = timedelta(hours=1)
MAX_AWSCRT_MISMATCH_RETRY_INTERVAL: Final = timedelta(hours=12)
AWSCRT_MISMATCH_TRACE_FILE: Final = "awscrt/mqtt.py"
AWSCRT_MISMATCH_TRACE_NAME: Final = "connect"
# Repair issue raised while awscrt is mismatched, and cleared by the next login.
AWSCRT_MISMATCH_ISSUE_ID: Final = "awscrt_version_mismatch"
AlarmRefreshCallback = Callable[[], Awaitable[None] | None]
RESTORE_ALARM_SLOTS_STORE_VERSION: Final = 1
RESTORE_ALARM_SLOTS_SAVE_DELAY: Final = 5
FAVORITE_SLOTS_STORE_VERSION: Final = 1
FAVORITE_SLOTS_SAVE_DELAY: Final = 5


def restore_alarm_slots_store_key(entry_id: str) -> str:
    """Return the storage key of a config entry's original Restore alarm slots.

    Args:
        entry_id: The config entry's id.

    Returns:
        The key, under Home Assistant's ``.storage`` directory.
    """
    return f"{DOMAIN}.restore_alarm_slots.{entry_id}"


def favorite_slots_store_key(entry_id: str) -> str:
    """Return the storage key of a config entry's favorite slots.

    Args:
        entry_id: The config entry's id.

    Returns:
        The key, under Home Assistant's ``.storage`` directory.
    """
    return f"{DOMAIN}.favorite_slots.{entry_id}"


type HatchConfigEntry = ConfigEntry["HatchDataUpdateCoordinator"]
"""A Hatch config entry; its ``runtime_data`` is the account's coordinator."""


class HatchDataUpdateCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Coordinate Hatch device updates."""

    mqtt_connection = None
    expiration_time: float | None = None
    # Shared across coordinator instances (keyed by account email) so a retry
    # backoff survives the config entry being reloaded.
    _retry_backoff_until: ClassVar[dict[str, datetime]] = {}
    _retry_backoff_attempts: ClassVar[dict[str, int]] = {}
    _retry_backoff_reasons: ClassVar[dict[str, str]] = {}

    def __init__(
        self,
        hass: HomeAssistant,
        email: str,
        password: str,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the device."""
        self.email: str = email
        self.password: str = password
        self.rest_devices: list[RestDevice] = []
        self._alarm_refresh_callbacks: set[AlarmRefreshCallback] = set()
        self._alarm_refresh_lock = asyncio.Lock()
        self._alarm_refresh_unsub: Callable[[], None] | None = None
        # The original Restore's alarms change id on every edit; slots keep
        # their entities stable. Persisted once async_load_restore_alarm_slots
        # has run.
        self.restore_alarm_slots = RestoreAlarmSlots()
        self._restore_alarm_slots_store: Store[dict[str, Any]] | None = None
        # Favorites change id on every edit in the Hatch app; slots keep their
        # scenes stable. Persisted once async_load_favorite_slots has run.
        self.favorite_slots = FavoriteSlots()
        self._favorite_slots_store: Store[dict[str, Any]] | None = None

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}-{self.email}",
            always_update=False,
        )

    async def _async_unsubscribe_shadows(self) -> None:
        # Every device holds two AWS IoT shadow subscriptions, and awscrt keeps
        # a native reference to each subscription callback. Those references are
        # invisible to Python's garbage collector, so dropping our own reference
        # to the device is not enough to reclaim it -- the device, its shadow
        # client and the TLS context underneath survive until the subscriptions
        # go away. Skipping this stranded one connection graph per reconnect,
        # which is hourly, for as long as the process ran.
        #
        # Has to happen before the disconnect below, while the connection can
        # still carry the UNSUBSCRIBE. async_unsubscribe awaits each UNSUBACK
        # without blocking the event loop.
        if not self.rest_devices:
            return

        rest_devices = self.rest_devices

        async def _unsubscribe() -> None:
            for rest_device in rest_devices:
                await rest_device.async_unsubscribe()

        try:
            await asyncio.wait_for(_unsubscribe(), timeout=MQTT_UNSUBSCRIBE_TIMEOUT * 2)
        except Exception as error:
            # Best effort: a failure here costs memory, not correctness, and the
            # reconnect matters more than the cleanup.
            _LOGGER.error("shadow unsubscribe failed during teardown", exc_info=error)

    async def _async_disconnect_mqtt(self) -> None:
        # disconnect() returns a future that never resolves if the connection
        # is already broken, so the wait is bounded by MQTT_DISCONNECT_TIMEOUT.
        # The call itself only queues the disconnect, so it is awaited here
        # rather than blocking an executor thread on .result().
        if self.mqtt_connection is None:
            return
        mqtt_connection = self.mqtt_connection
        self.mqtt_connection = None

        try:
            async with asyncio.timeout(MQTT_DISCONNECT_TIMEOUT):
                # shield: on timeout, leave awscrt's future uncancelled, since awscrt
                # completes it later from its own thread and set_result() on a
                # cancelled future raises InvalidStateError there.
                await asyncio.shield(asyncio.wrap_future(mqtt_connection.disconnect()))
        except Exception as error:
            _LOGGER.error("mqtt_connection disconnect failed during reconnect", exc_info=error)

    def _rest_device_unsub(self) -> None:
        for rest_device in self.rest_devices:
            rest_device.remove_callback(self.async_update_listeners)

    def async_start_alarm_refresh(self) -> None:
        """Start periodic alarm refreshes."""
        if self._alarm_refresh_unsub is not None:
            return

        self._alarm_refresh_unsub = async_track_time_interval(
            self.hass,
            self._async_handle_alarm_refresh_interval,
            ALARM_REFRESH_INTERVAL,
        )

    def async_add_alarm_refresh_callback(
        self,
        callback: AlarmRefreshCallback,
    ) -> Callable[[], None]:
        """Register a callback run after alarms are refreshed."""
        self._alarm_refresh_callbacks.add(callback)

        def remove_callback() -> None:
            self._alarm_refresh_callbacks.discard(callback)

        return remove_callback

    async def _async_handle_alarm_refresh_interval(self, now: datetime) -> None:
        try:
            await self.async_refresh_alarms()
        except Exception as error:
            _LOGGER.exception(
                "Unhandled error during scheduled Hatch alarm refresh",
                exc_info=error,
            )

    async def async_refresh_alarms(self) -> None:
        """Refresh alarms for all devices."""
        alarm_devices = [
            rest_device
            for rest_device in scheduled_alarm_devices(self.rest_devices)
            if rest_device.alarm_capable or rest_device.alarms_loaded
        ]
        if not alarm_devices:
            return

        async with self._alarm_refresh_lock:
            refresh_results = await asyncio.gather(
                *(rest_device.refresh_alarms() for rest_device in alarm_devices),
                return_exceptions=True,
            )

        refreshed = False
        for rest_device, result in zip(alarm_devices, refresh_results, strict=True):
            if isinstance(result, Exception):
                _LOGGER.warning(
                    "Failed to refresh Hatch alarms for %s",
                    rest_device.device_name,
                    exc_info=result,
                )
                continue
            refreshed = True

        if refreshed:
            await self._async_notify_alarm_refresh_callbacks()

    async def _async_notify_alarm_refresh_callbacks(self) -> None:
        for callback in tuple(self._alarm_refresh_callbacks):
            try:
                result = callback()
                if isawaitable(result):
                    await result
            except Exception as error:
                _LOGGER.exception(
                    "Hatch alarm refresh callback failed",
                    exc_info=error,
                )

    def _clear_retry_backoff(self) -> None:
        self._retry_backoff_until.pop(self.email, None)
        self._retry_backoff_attempts.pop(self.email, None)
        self._retry_backoff_reasons.pop(self.email, None)

    def _apply_retry_backoff(
        self,
        *,
        reason: str,
        error: Exception,
        base_delay: timedelta,
        maximum_delay: timedelta,
        log_message: str,
    ) -> None:
        if self._retry_backoff_reasons.get(self.email) == reason:
            attempts = self._retry_backoff_attempts.get(self.email, 0) + 1
        else:
            attempts = 1

        delay_seconds = min(
            base_delay.total_seconds() * (2 ** (attempts - 1)),
            maximum_delay.total_seconds(),
        )
        delay = timedelta(seconds=delay_seconds)
        retry_at = datetime.now(UTC) + delay

        self._retry_backoff_reasons[self.email] = reason
        self._retry_backoff_attempts[self.email] = attempts
        self._retry_backoff_until[self.email] = retry_at
        self.update_interval = delay

        _LOGGER.warning(
            "%s Retrying for %s at %s after %s consecutive %s failure(s).",
            log_message,
            self.email,
            retry_at.isoformat(),
            attempts,
            reason,
            exc_info=error,
        )

    def _raise_if_retry_backoff_active(self) -> None:
        retry_at = self._retry_backoff_until.get(self.email)
        if retry_at is None:
            return

        remaining = retry_at - datetime.now(UTC)
        if remaining <= timedelta(0):
            return

        self.update_interval = remaining
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="retry_backoff",
            translation_placeholders={"retry_at": retry_at.isoformat()},
        )

    def _is_awscrt_connect_signature_mismatch(self, error: Exception) -> bool:
        if not isinstance(error, TypeError) or "argument" not in str(error):
            return False

        return any(
            frame.filename.endswith(AWSCRT_MISMATCH_TRACE_FILE)
            and frame.name == AWSCRT_MISMATCH_TRACE_NAME
            for frame in traceback.extract_tb(error.__traceback__)
        )

    async def _async_update_data(self) -> list[dict[str, Any]]:
        self._raise_if_retry_backoff_active()
        try:
            _LOGGER.debug("_async_update_data: %s", self.email)
            await self._async_unsubscribe_shadows()
            await self._async_disconnect_mqtt()
            self._rest_device_unsub()

            def disconnect(**kwargs: Any) -> None:
                """Log that the MQTT connection was interrupted.

                Args:
                    **kwargs: Keyword arguments awscrt passes (``connection``, ``error``).
                """
                _LOGGER.debug("disconnected")

            def resumed(**kwargs: Any) -> None:
                """Log that the MQTT connection was resumed.

                Args:
                    **kwargs: Keyword arguments awscrt passes (``connection``,
                        ``return_code``, ``session_present``).
                """
                _LOGGER.debug("resumed")

            client_session = async_get_clientsession(self.hass)
            (
                _,
                self.mqtt_connection,
                self.rest_devices,
                self.expiration_time,
            ) = await get_rest_devices(
                email=self.email,
                password=self.password,
                client_session=client_session,
                on_connection_interrupted=disconnect,
                on_connection_resumed=resumed,
                # A rate limit raises RateError straight away so the backoff below
                # (15 minutes, doubling to 6 hours) is the only retry policy. The
                # library's own 2/4/8 second retries would spend more requests on
                # an account Hatch is already limiting.
                rate_limit_retries=0,
            )
            _LOGGER.debug(
                "credentials expire at: %s", datetime.fromtimestamp(self.expiration_time, UTC)
            )
            self.update_interval = datetime.fromtimestamp(
                self.expiration_time - 60, UTC
            ) - datetime.now(UTC)
            self._clear_retry_backoff()
            # Logging in worked, so awscrt is fine (again).
            ir.async_delete_issue(self.hass, DOMAIN, AWSCRT_MISMATCH_ISSUE_ID)
            for rest_device in self.rest_devices:
                rest_device.register_callback(self.async_update_listeners)
            # Re-login replaces every RestDevice instance, so alarm-derived entities
            # must reconcile against the new objects to keep references current.
            await self._async_notify_alarm_refresh_callbacks()
            return [rest_device.as_dict() for rest_device in self.rest_devices]
        except AuthError as error:
            self._clear_retry_backoff()
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from error
        except RateError as error:
            self._apply_retry_backoff(
                reason="rate_limit",
                error=error,
                base_delay=RATE_LIMIT_RETRY_INTERVAL,
                maximum_delay=MAX_RATE_LIMIT_RETRY_INTERVAL,
                log_message=(
                    "Hatch API rate limit exceeded. Delaying future login attempts to "
                    "avoid burning additional requests."
                ),
            )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                translation_placeholders={"error": str(error)},
            ) from error
        except Exception as error:
            if self._is_awscrt_connect_signature_mismatch(error):
                self._apply_retry_backoff(
                    reason="awscrt_signature_mismatch",
                    error=error,
                    base_delay=AWSCRT_MISMATCH_RETRY_INTERVAL,
                    maximum_delay=MAX_AWSCRT_MISMATCH_RETRY_INTERVAL,
                    log_message=(
                        "Detected an awscrt Python/native MQTT signature mismatch. "
                        "Delaying retries because repeated setup attempts will keep "
                        "hitting Hatch login while this environment is broken."
                    ),
                )
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    AWSCRT_MISMATCH_ISSUE_ID,
                    is_fixable=False,
                    severity=ir.IssueSeverity.ERROR,
                    translation_key=AWSCRT_MISMATCH_ISSUE_ID,
                )
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="awscrt_mismatch",
                    translation_placeholders={"error": str(error)},
                ) from error
            _LOGGER.exception("Failed to update Hatch devices")
            self.update_interval = DEFAULT_RETRY_INTERVAL
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(error)},
            ) from error

    async def async_shutdown(self) -> None:
        """Cancel any scheduled call, and ignore new runs."""
        if self._alarm_refresh_unsub is not None:
            self._alarm_refresh_unsub()
            self._alarm_refresh_unsub = None
        self._alarm_refresh_callbacks.clear()
        await self._async_unsubscribe_shadows()
        await self._async_disconnect_mqtt()
        self._rest_device_unsub()
        await super().async_shutdown()

    async def async_load_restore_alarm_slots(self) -> None:
        """Load the original Restore alarm slots saved for this config entry.

        Without a config entry the slots are kept in memory only.
        """
        if self.config_entry is None:
            return
        self._restore_alarm_slots_store = Store(
            self.hass,
            RESTORE_ALARM_SLOTS_STORE_VERSION,
            restore_alarm_slots_store_key(self.config_entry.entry_id),
        )
        self.restore_alarm_slots = RestoreAlarmSlots(
            await self._restore_alarm_slots_store.async_load()
        )

    def _save_restore_alarm_slots(self) -> None:
        """Queue a save of the alarm slots, once they have been loaded."""
        if self._restore_alarm_slots_store is not None:
            self._restore_alarm_slots_store.async_delay_save(
                self.restore_alarm_slots.as_dict, RESTORE_ALARM_SLOTS_SAVE_DELAY
            )

    async def async_load_favorite_slots(self) -> None:
        """Load the favorite slots saved for this config entry.

        Without a config entry the slots are kept in memory only.
        """
        if self.config_entry is None:
            return
        self._favorite_slots_store = Store(
            self.hass,
            FAVORITE_SLOTS_STORE_VERSION,
            favorite_slots_store_key(self.config_entry.entry_id),
        )
        self.favorite_slots = FavoriteSlots(await self._favorite_slots_store.async_load())

    def favorites_by_slot(
        self, rest_device: ShadowClientSubscriberMixin
    ) -> dict[str, dict[str, Any]]:
        """Return a device's favorites by slot key, in display order.

        Args:
            rest_device: The device.

        Returns:
            The favorites by slot key; empty for a device without favorites.
        """
        favorites = rest_device.favorites
        if not isinstance(favorites, list):
            return {}
        by_slot, changed = self.favorite_slots.reconcile(rest_device.thing_name, favorites)
        if changed:
            _LOGGER.debug(
                "favorite slots for %s changed: %s",
                rest_device.thing_name,
                self.favorite_slots.slots(rest_device.thing_name),
            )
            if self._favorite_slots_store is not None:
                self._favorite_slots_store.async_delay_save(
                    self.favorite_slots.as_dict, FAVORITE_SLOTS_SAVE_DELAY
                )
        return by_slot

    def restore_alarms_by_slot(self, rest_device: Restore) -> dict[str, dict[str, Any]]:
        """Return an original Restore's alarms by slot key.

        Args:
            rest_device: The device.

        Returns:
            The alarms by slot key; empty until the device's alarms have loaded.
        """
        if not rest_device.restore_alarms_loaded:
            return {}
        alarms, changed = self.restore_alarm_slots.reconcile(
            rest_device.thing_name, rest_device.restore_alarms
        )
        if changed:
            self._save_restore_alarm_slots()
        return alarms

    def restore_alarm(self, rest_device: Restore | None, slot_key: str) -> dict[str, Any] | None:
        """Return the alarm in one of an original Restore's slots.

        Args:
            rest_device: The device, or None if it is gone.
            slot_key: The slot.

        Returns:
            The alarm, or None if the slot is empty.
        """
        if rest_device is None:
            return None
        return self.restore_alarms_by_slot(rest_device).get(slot_key)

    def _restore_alarm_id(self, rest_device: Restore, slot_key: str) -> int:
        """Return the id of the alarm in a slot.

        Args:
            rest_device: The device.
            slot_key: The slot.

        Returns:
            The alarm's current id.

        Raises:
            ValueError: The slot is empty.
        """
        alarm = self.restore_alarm(rest_device, slot_key)
        if alarm is None:
            raise ValueError(f"{rest_device.device_name} has no alarm in slot {slot_key}")
        return int(alarm["id"])

    async def async_set_restore_alarm_enabled(
        self, rest_device: Restore, slot_key: str, enabled: bool
    ) -> None:
        """Turn the alarm in a slot on or off.

        Args:
            rest_device: The device.
            slot_key: The slot.
            enabled: Whether the alarm goes off.
        """
        await rest_device.set_restore_alarm_enabled(
            self._restore_alarm_id(rest_device, slot_key), enabled
        )

    async def async_set_restore_alarm_schedule(
        self,
        rest_device: Restore,
        slot_key: str,
        wake_time: time | None = None,
        weekdays: Iterable[str] | None = None,
    ) -> None:
        """Change the time and/or days of the alarm in a slot.

        The edit gives the alarm a new id; the slot follows it.

        Args:
            rest_device: The device.
            slot_key: The slot.
            wake_time: The new time of day; None keeps the current one.
            weekdays: The new repeat days; None keeps the current ones.
        """
        old_alarm_id = self._restore_alarm_id(rest_device, slot_key)
        new_alarm_id = await rest_device.set_restore_alarm_schedule(
            old_alarm_id, wake_time=wake_time, weekdays=weekdays
        )
        if self.restore_alarm_slots.replace(rest_device.thing_name, old_alarm_id, new_alarm_id):
            self._save_restore_alarm_slots()

    def rest_device_by_thing_name(self, thing_name: str) -> RestDevice | None:
        """Return the Hatch device with the given thing name."""
        return next(
            (
                rest_device
                for rest_device in self.rest_devices
                if rest_device.thing_name == thing_name
            ),
            None,
        )
