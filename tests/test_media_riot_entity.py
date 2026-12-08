"""Tests for the Hatch riot media player entity."""

from unittest.mock import MagicMock, patch

from hatch_rest_api import (
    RestBaby,
    RestBabyAudioTrack,
    RestIot,
    RestoreIot,
    RestoreV4,
    RestoreV5,
    RIoTAudioTrack,
)
from hatch_rest_api.const import NO_SOUND_ID
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.ha_hatch.custom_sounds import CustomSound
from custom_components.ha_hatch.media_riot_entity import MediaRiotEntity

from .conftest import run_commands_on_mock

RESTORE_CATALOG = [
    {"id": 20001, "title": "432 Hz Ambience", "wavUrl": "https://example.invalid/432.wav"},
    {"id": 20002, "title": "Meditative Flute", "wavUrl": "https://example.invalid/flute.wav"},
]
CUSTOM_SOUNDS: dict[str, CustomSound] = {
    "ClassicOcean": {
        "id": 10165,
        "title": "ClassicOcean",
        "wavUrl": "https://example.invalid/sounds/Classic%20Ocean.wav",
    }
}
RIOT_TRACK_NAMES = {track.name for track in RIoTAudioTrack if track is not RIoTAudioTrack.NONE}


def _media_entity(
    device_class: type,
    sounds: list[dict[str, object]] | None = None,
    custom_sounds: dict[str, CustomSound] | None = None,
) -> tuple[MediaRiotEntity, MagicMock]:
    """Build a media entity backed by a mocked coordinator and device.

    Args:
        device_class: hatch_rest_api device class the mocked device is specced on.
        sounds: Sound catalog the device was created with.
        custom_sounds: User-defined sounds offered by the entity.

    Returns:
        The media entity under test and its mocked device.
    """
    rest_device = run_commands_on_mock(MagicMock(spec=device_class))
    rest_device.device_name = "Hatch"
    rest_device.mac = "AA:BB:CC:DD:EE:FF"
    rest_device.firmware_version = "1.0"
    rest_device.sound_id = NO_SOUND_ID
    rest_device.is_playing = False
    if hasattr(device_class, "audio_track"):
        rest_device.audio_track = None
    sounds = sounds or []
    rest_device.sounds_by_name = {sound["title"]: sound for sound in sounds}
    rest_device.sounds_by_id = {sound["id"]: sound for sound in sounds}
    coordinator = MagicMock()
    coordinator.rest_device_by_thing_name.return_value = rest_device
    entity = MediaRiotEntity(
        coordinator=coordinator, thing_name="thing", custom_sounds=custom_sounds
    )
    return entity, rest_device


@pytest.mark.parametrize("device_class", [RestoreV4, RestoreV5])
def test_restore_offers_only_its_catalog(device_class: type) -> None:
    """A Restore lists the sounds in its own catalog and none of the Rest tracks."""
    entity, _ = _media_entity(device_class, RESTORE_CATALOG)

    assert entity.sound_mode_list == ["432 Hz Ambience", "Meditative Flute"]


@pytest.mark.parametrize("device_class", [RestoreV4, RestoreV5])
@pytest.mark.parametrize("sound_mode", ["Meditative Flute", "Rain"])
async def test_restore_select_sound_mode_uses_set_sound(
    device_class: type, sound_mode: str
) -> None:
    """A Restore plays any sound mode by title, including a Rest track name.

    RestoreV4/V5 have no set_audio_track; a Rest track name used to raise
    AttributeError ('RestoreV4' object has no attribute 'set_audio_track').
    """
    entity, rest_device = _media_entity(device_class, RESTORE_CATALOG)

    await entity.async_select_sound_mode(sound_mode)

    rest_device.set_sound.assert_called_once_with(sound_mode)


async def test_restore_media_play_starts_first_catalog_sound() -> None:
    """Play on an idle Restore with no current sound starts its first catalog sound."""
    entity, rest_device = _media_entity(RestoreV4, RESTORE_CATALOG)

    await entity.async_media_play()

    rest_device.set_sound.assert_called_once_with("432 Hz Ambience")


async def test_restore_iot_without_sounds_play_does_nothing() -> None:
    """A device with no sounds to offer ignores play instead of raising IndexError."""
    entity, rest_device = _media_entity(RestoreIot)

    assert entity.sound_mode_list == []
    await entity.async_media_play()

    assert rest_device.method_calls == []


async def test_restore_iot_rejects_sound_modes() -> None:
    """The Restore (1st gen) has no set_sound, so it isn't offered custom sounds.

    Selecting a sound mode raises a validation error instead of AttributeError
    ('RestoreIot' object has no attribute 'set_sound').
    """
    entity, rest_device = _media_entity(RestoreIot, custom_sounds=CUSTOM_SOUNDS)

    assert "ClassicOcean" not in (entity.sound_mode_list or [])
    with pytest.raises(ServiceValidationError):
        await entity.async_select_sound_mode("ClassicOcean")

    assert rest_device.method_calls == []


async def test_rest_iot_keeps_built_in_tracks() -> None:
    """A Rest+ lists the built-in tracks and plays them with set_audio_track."""
    entity, rest_device = _media_entity(RestIot)

    assert set(entity.sound_mode_list or []) >= RIOT_TRACK_NAMES
    await entity.async_select_sound_mode("BrownNoise")

    rest_device.set_audio_track.assert_called_once_with(RIoTAudioTrack.BrownNoise)
    rest_device.set_sound.assert_not_called()


async def test_rest_baby_keeps_built_in_tracks() -> None:
    """A Rest Baby plays its built-in tracks with set_audio_track."""
    track = next(t for t in RestBabyAudioTrack if t is not RestBabyAudioTrack.NONE)
    entity, rest_device = _media_entity(RestBaby)

    assert track.name in (entity.sound_mode_list or [])
    await entity.async_select_sound_mode(track.name)

    rest_device.set_audio_track.assert_called_once_with(track)


async def test_media_stop_rest_iot_stops_sound_only() -> None:
    """Stopping a Rest+ stops only its sound, leaving the light as it is."""
    entity, rest_device = _media_entity(RestIot)

    await entity.async_media_stop()

    rest_device.stop_sound.assert_called_once_with()
    rest_device.turn_off.assert_not_called()


@pytest.mark.parametrize("device_class", [RestBaby, RestoreIot, RestoreV4, RestoreV5])
async def test_media_stop_turns_off_devices_without_stop_sound(device_class: type) -> None:
    """Devices with no sound-only stop are turned off."""
    entity, rest_device = _media_entity(device_class)

    await entity.async_media_stop()

    rest_device.turn_off.assert_called_once_with()


@pytest.mark.parametrize("device_class", [RestIot, RestBaby, RestoreV4, RestoreV5])
async def test_custom_sound_is_offered_and_played_by_payload(device_class: type) -> None:
    """A custom sound is listed and played by passing its full payload to set_sound."""
    entity, rest_device = _media_entity(device_class, custom_sounds=CUSTOM_SOUNDS)

    assert "ClassicOcean" in (entity.sound_mode_list or [])
    await entity.async_select_sound_mode("ClassicOcean")

    rest_device.set_sound.assert_called_once_with(CUSTOM_SOUNDS["ClassicOcean"])
    if hasattr(device_class, "set_audio_track"):
        rest_device.set_audio_track.assert_not_called()


@pytest.mark.parametrize("device_class", [RestIot, RestoreV5])
def test_playing_custom_sound_is_the_sound_mode(device_class: type) -> None:
    """While a custom sound plays, its name is the sound mode and is described."""
    entity, rest_device = _media_entity(device_class, custom_sounds=CUSTOM_SOUNDS)
    rest_device.sound_id = 10165
    rest_device.current_playing = "remote"
    rest_device.favorites = []

    assert entity.sound_mode == "ClassicOcean"
    attributes = entity.extra_state_attributes or {}
    assert attributes["current_sound_id"] == 10165
    assert attributes["current_sound_title"] == "ClassicOcean"
    assert attributes["current_sound_filename"] == "Classic Ocean.wav"


def test_catalog_sound_attributes_without_custom_sounds() -> None:
    """Catalog sounds are described in the attributes without any custom sounds."""
    entity, rest_device = _media_entity(RestoreV5, RESTORE_CATALOG)
    rest_device.sound_id = 20002
    rest_device.current_playing = "remote"
    rest_device.favorites = []

    assert entity.sound_mode == "Meditative Flute"
    attributes = entity.extra_state_attributes or {}
    assert attributes["current_sound_title"] == "Meditative Flute"
    assert attributes["current_sound_filename"] == "flute.wav"


@pytest.mark.parametrize(
    ("device_class", "none_track"),
    [
        (RestIot, RIoTAudioTrack.NONE),
        (RestBaby, RestBabyAudioTrack.NONE),
    ],
)
def test_sound_mode_is_none_when_audio_track_is_none(
    device_class: type, none_track: RIoTAudioTrack | RestBabyAudioTrack
) -> None:
    """A stopped RestIot or RestBaby reports sound_mode as None, not 'NONE'."""
    entity, rest_device = _media_entity(device_class)
    rest_device.audio_track = none_track

    assert entity.sound_mode is None


@pytest.mark.parametrize(
    ("device_class", "none_track"),
    [
        (RestIot, RIoTAudioTrack.NONE),
        (RestBaby, RestBabyAudioTrack.NONE),
    ],
)
async def test_play_when_audio_track_is_none_starts_first_sound_instead_of_turning_off(
    device_class: type, none_track: RIoTAudioTrack | RestBabyAudioTrack
) -> None:
    """Play on an idle RestIot or RestBaby with track NONE starts the first sound."""
    entity, rest_device = _media_entity(device_class)
    rest_device.audio_track = none_track

    await entity.async_media_play()

    rest_device.turn_off.assert_not_called()
    assert rest_device.set_audio_track.called or rest_device.set_sound.called


async def test_rest_iot_play_resumes_previous_track_after_stop() -> None:
    """Pressing play after stopping a RestIot resumes the previous built-in track."""
    entity, rest_device = _media_entity(RestIot)

    await entity.async_select_sound_mode("BrownNoise")
    await entity.async_media_stop()
    rest_device.audio_track = RIoTAudioTrack.NONE
    rest_device.is_playing = False
    rest_device.set_audio_track.reset_mock()

    await entity.async_media_play()

    rest_device.set_audio_track.assert_called_once_with(RIoTAudioTrack.BrownNoise)


async def test_rest_baby_play_resumes_previous_track_after_stop() -> None:
    """Pressing play after stopping a RestBaby resumes the previous built-in track."""
    track = next(t for t in RestBabyAudioTrack if t is not RestBabyAudioTrack.NONE)
    entity, rest_device = _media_entity(RestBaby)

    await entity.async_select_sound_mode(track.name)
    await entity.async_media_stop()
    rest_device.audio_track = RestBabyAudioTrack.NONE
    rest_device.is_playing = False
    rest_device.set_audio_track.reset_mock()

    await entity.async_media_play()

    rest_device.set_audio_track.assert_called_once_with(track)


async def test_restore_v5_play_resumes_previous_catalog_sound_after_stop() -> None:
    """Pressing play after stopping a RestoreV5 resumes the previous catalog sound."""
    entity, rest_device = _media_entity(RestoreV5, RESTORE_CATALOG)

    await entity.async_select_sound_mode("Meditative Flute")
    await entity.async_media_stop()
    rest_device.sound_id = NO_SOUND_ID
    rest_device.is_playing = False
    rest_device.set_sound.reset_mock()

    await entity.async_media_play()

    rest_device.set_sound.assert_called_once_with("Meditative Flute")


async def test_rest_iot_play_resumes_custom_sound_after_stop() -> None:
    """Pressing play after stopping resumes a previously selected custom sound."""
    entity, rest_device = _media_entity(RestIot, custom_sounds=CUSTOM_SOUNDS)

    await entity.async_select_sound_mode("ClassicOcean")
    await entity.async_media_stop()
    rest_device.audio_track = RIoTAudioTrack.NONE
    rest_device.sound_id = NO_SOUND_ID
    rest_device.is_playing = False
    rest_device.set_sound.reset_mock()

    await entity.async_media_play()

    rest_device.set_sound.assert_called_once_with(CUSTOM_SOUNDS["ClassicOcean"])


async def test_rest_iot_play_resumes_sound_started_externally() -> None:
    """A sound reported via coordinator update is remembered after stopping."""
    entity, rest_device = _media_entity(RestIot)

    with patch.object(entity, "schedule_update_ha_state"):
        rest_device.audio_track = RIoTAudioTrack.Ocean
        rest_device.is_playing = True
        entity._handle_coordinator_update()
        rest_device.audio_track = RIoTAudioTrack.NONE
        rest_device.is_playing = False
        entity._handle_coordinator_update()

    await entity.async_media_play()

    rest_device.set_audio_track.assert_called_once_with(RIoTAudioTrack.Ocean)


async def test_stop_remembers_currently_playing_sound_without_coordinator_update() -> None:
    """Stopping remembers the active sound mode even without a prior coordinator update."""
    entity, rest_device = _media_entity(RestIot)
    rest_device.audio_track = RIoTAudioTrack.Rain
    rest_device.is_playing = True

    await entity.async_media_stop()
    rest_device.audio_track = RIoTAudioTrack.NONE
    rest_device.is_playing = False

    await entity.async_media_play()

    rest_device.set_audio_track.assert_called_once_with(RIoTAudioTrack.Rain)


@pytest.mark.parametrize("invalid_sound", ["NONE", "NotASound"])
async def test_invalid_sound_mode_does_not_overwrite_last_sound_mode(invalid_sound: str) -> None:
    """Selecting NONE or an unknown sound does not overwrite the remembered last sound mode."""
    entity, rest_device = _media_entity(RestIot)

    await entity.async_select_sound_mode("BrownNoise")
    await entity.async_select_sound_mode(invalid_sound)
    rest_device.audio_track = RIoTAudioTrack.NONE
    rest_device.is_playing = False
    rest_device.set_audio_track.reset_mock()

    await entity.async_media_play()

    rest_device.set_audio_track.assert_called_once_with(RIoTAudioTrack.BrownNoise)
