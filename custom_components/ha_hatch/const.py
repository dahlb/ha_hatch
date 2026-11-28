"""Constants for the Hatch integration."""

# Configuration Constants
from homeassistant.const import Platform

DOMAIN: str = "ha_hatch"
VERSION: str = "1.34.10"

# Integration Setting Constants
CONFIG_FLOW_VERSION: int = 2
CONFIG_TURN_ON_MEDIA: str = "turn_on_media"
CONFIG_TURN_ON_LIGHT: str = "turn_on_light"
CONFIG_TURN_ON_DEFAULT: bool = True
CONFIG_NUMBERED_PRESET_SCENES: str = "numbered_preset_scenes"
CONFIG_NUMBERED_PRESET_SCENES_DEFAULT: bool = False

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SCENE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]
