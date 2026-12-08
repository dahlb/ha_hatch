"""Media player entity for Hatch Rest devices."""

from __future__ import annotations

import logging
from typing import Any

from hatch_rest_api import (
    REST_MINI_AUDIO_TRACKS,
    REST_PLUS_AUDIO_TRACKS,
    RestMini,
    RestMiniAudioTrack,
    RestPlus,
    RestPlusAudioTrack,
)
from homeassistant.components.media_player import MediaPlayerDeviceClass, MediaPlayerEntity
from homeassistant.components.media_player.const import (
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)

from .commands import translate_command_errors
from .hatch_data_update_coordinator import HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity

_LOGGER = logging.getLogger(__name__)


class MediaRestEntity(HatchEntity[RestMini | RestPlus], MediaPlayerEntity):
    """Media rest entity."""

    _attr_media_content_type = MediaType.MUSIC
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER

    def __init__(
        self, coordinator: HatchDataUpdateCoordinator, thing_name: str, config_turn_on_media: bool
    ) -> None:
        """Initialize the media rest entity."""
        super().__init__(coordinator=coordinator, thing_name=thing_name, entity_type="Media Player")
        self.config_turn_on_media: bool = config_turn_on_media
        # The devices cannot pause: silencing them clears the track, so only
        # stop is offered, as on the riot media player.
        if isinstance(self.rest_device, RestMini):
            self._attr_sound_mode_list = [x.name for x in REST_MINI_AUDIO_TRACKS[1:]]
            self._attr_supported_features = (
                MediaPlayerEntityFeature.PLAY
                | MediaPlayerEntityFeature.STOP
                | MediaPlayerEntityFeature.SELECT_SOUND_MODE
                | MediaPlayerEntityFeature.VOLUME_SET
                | MediaPlayerEntityFeature.VOLUME_STEP
            )
        else:
            self._attr_sound_mode_list = [x.name for x in REST_PLUS_AUDIO_TRACKS[1:]]
            self._attr_supported_features = (
                MediaPlayerEntityFeature.PLAY
                | MediaPlayerEntityFeature.STOP
                | MediaPlayerEntityFeature.SELECT_SOUND_MODE
                | MediaPlayerEntityFeature.VOLUME_SET
                | MediaPlayerEntityFeature.VOLUME_STEP
                | MediaPlayerEntityFeature.TURN_ON
                | MediaPlayerEntityFeature.TURN_OFF
            )
        self._last_sound_mode: str | None = self.sound_mode

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if (sound_mode := self.sound_mode) is not None:
            self._last_sound_mode = sound_mode
        super()._handle_coordinator_update()

    @property
    def state(self) -> MediaPlayerState | None:
        """Return the media player state."""
        if isinstance(self.rest_device, RestMini) or self.rest_device.is_on:
            if self.rest_device.is_playing:
                return MediaPlayerState.PLAYING
            return MediaPlayerState.IDLE
        return MediaPlayerState.OFF

    @property
    def sound_mode(self) -> str | None:
        """Return the current sound mode, or None when silent or unreported."""
        audio_track = self.rest_device.audio_track
        if audio_track is None or audio_track in (
            RestMiniAudioTrack.NONE,
            RestPlusAudioTrack.NONE,
        ):
            return None
        return audio_track.name

    @property
    def volume_level(self) -> float | None:
        """Return the volume level (0..1), or None before the device reports one."""
        volume = self.rest_device.volume
        return volume / 100 if volume is not None else None

    async def _async_set_track(self, sound_mode: str | None) -> None:
        """Play the named track, or stop playback if the name matches no track."""
        device = self.rest_device
        if isinstance(device, RestMini):
            mini_track = next(
                (track for track in REST_MINI_AUDIO_TRACKS if track.name == sound_mode),
                RestMiniAudioTrack.NONE,
            )
            await device.async_command(device.set_audio_track, mini_track)
        else:
            plus_track = next(
                (track for track in REST_PLUS_AUDIO_TRACKS if track.name == sound_mode),
                RestPlusAudioTrack.NONE,
            )
            await device.async_command(device.set_audio_track, plus_track)

    @translate_command_errors
    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume level (0..1)."""
        await self.rest_device.async_command(self.rest_device.set_volume, round(volume * 100))

    @translate_command_errors
    async def async_media_play(self) -> None:
        """Start or resume playback."""
        sound_mode = (
            self.sound_mode
            or self._last_sound_mode
            or next(iter(self._attr_sound_mode_list or []), None)
        )
        if sound_mode is None:
            return
        await self._async_set_track(sound_mode)
        if self.config_turn_on_media:
            await self.async_turn_on()

    @translate_command_errors
    async def async_media_stop(self) -> None:
        """Stop playback."""
        if (sound_mode := self.sound_mode) is not None:
            self._last_sound_mode = sound_mode
        await self._async_set_track(None)

    @translate_command_errors
    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select a sound mode."""
        await self._async_set_track(sound_mode)
        if self._attr_sound_mode_list and sound_mode in self._attr_sound_mode_list:
            self._last_sound_mode = sound_mode
        if self.config_turn_on_media:
            await self.async_turn_on()

    @translate_command_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the entity off."""
        await self.async_media_stop()

    @translate_command_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the entity on."""
        if isinstance(self.rest_device, RestPlus):
            await self.rest_device.async_command(self.rest_device.set_on, True)
