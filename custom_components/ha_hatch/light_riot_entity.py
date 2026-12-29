"""Light entity for Hatch Rest+ (riot) devices."""

from __future__ import annotations

from logging import getLogger
from typing import Any, ClassVar

from hatch_rest_api.iot_device import IotRestDevice
from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_RGB_COLOR, ColorMode, LightEntity

from .commands import translate_command_errors
from .hatch_data_update_coordinator import HatchDataUpdateCoordinator
from .hatch_entity import HatchEntity

_LOGGER = getLogger(__name__)


class LightRiotEntity(HatchEntity[IotRestDevice], LightEntity):
    """Light riot entity."""

    _attr_color_mode = ColorMode.RGB

    _DEFAULT_LIGHT_ON_COLORS: ClassVar[dict[str, int]] = {
        "r": 127,
        "g": 127,
        "b": 127,
        "w": 0,
        "brightness": 50,
    }

    def __init__(self, coordinator: HatchDataUpdateCoordinator, thing_name: str) -> None:
        """Initialize the light riot entity."""
        super().__init__(coordinator=coordinator, thing_name=thing_name, entity_type="Light")
        self._attr_supported_color_modes = {ColorMode.RGB}
        self._last_light_on_colors: dict[str, int] = dict(self._DEFAULT_LIGHT_ON_COLORS)

    @property
    def is_on(self) -> bool | None:
        """Return whether the entity is on."""
        if self.rest_device.is_light_on and any(self._rgbw):
            self._last_light_on_colors["r"] = self.rest_device.red
            self._last_light_on_colors["g"] = self.rest_device.green
            self._last_light_on_colors["b"] = self.rest_device.blue
            self._last_light_on_colors["w"] = self.rest_device.white
            self._last_light_on_colors["brightness"] = self.rest_device.brightness
        return self.rest_device.is_light_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness."""
        return int(round(self.rest_device.brightness / 100 * 255.0, 0))

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        """Return the rgb color value [int, int, int]."""
        return (
            self.rest_device.red,
            self.rest_device.green,
            self.rest_device.blue,
        )

    @property
    def _rgbw(self) -> tuple[int, int, int, int]:
        """Return the RGB color plus the white LED, which the device reports as a raw value."""
        return (*self.rgb_color, self.rest_device.white)

    def _current_or_last_rgbw(self) -> tuple[int, int, int, int]:
        """Return the device color, or the last visible one if the device reports black.

        The Hatch app's white uses only the white LED, so black means all four are 0.
        """
        rgbw = self._rgbw
        if any(rgbw):
            return rgbw
        last = self._last_light_on_colors
        return (last["r"], last["g"], last["b"], last["w"])

    @translate_command_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the entity on."""
        _LOGGER.debug("args:%s", kwargs)
        if ATTR_BRIGHTNESS in kwargs:
            # Convert Home Assistant brightness (0-255) to Abode brightness (0-99)
            # If 100 is sent to Abode, response is 99 causing an error
            brightness = round(kwargs[ATTR_BRIGHTNESS] * 100 / 255.0)
        else:
            brightness = round((self.brightness or 0) * 100 / 255.0)

        if kwargs:
            red, green, blue, white = self._current_or_last_rgbw()
            if rgb := kwargs.get(ATTR_RGB_COLOR):
                red, green, blue = rgb
                white = 65535 if red == green == blue == 255 else 0
            _LOGGER.debug(
                "Changing light rgbw to (%s,%s,%s,%s) and brightness to %s",
                red,
                green,
                blue,
                white,
                brightness,
            )
            await self.rest_device.async_command(
                self.rest_device.set_color, red, green, blue, white, brightness
            )
        else:
            # Turn on the light to the last known state/default state
            await self.rest_device.async_command(
                self.rest_device.set_color,
                self._last_light_on_colors["r"],
                self._last_light_on_colors["g"],
                self._last_light_on_colors["b"],
                self._last_light_on_colors["w"],
                self._last_light_on_colors["brightness"],
            )

    @translate_command_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the entity off."""
        await self.rest_device.async_command(self.rest_device.turn_light_off)
