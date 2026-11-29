"""icons.json names entities that exist, with Material Design icons."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

INTEGRATION = Path(__file__).parents[1] / "custom_components" / "ha_hatch"
ICONS: dict[str, Any] = json.loads((INTEGRATION / "icons.json").read_text())
STRINGS: dict[str, Any] = json.loads((INTEGRATION / "strings.json").read_text())
ENTITY_ICONS = [
    (platform, translation_key, icons)
    for platform, keys in ICONS["entity"].items()
    for translation_key, icons in keys.items()
]


@pytest.mark.parametrize(("platform", "translation_key", "icons"), ENTITY_ICONS)
def test_each_icon_belongs_to_a_translated_entity(
    platform: str, translation_key: str, icons: dict[str, Any]
) -> None:
    """Each icon is for an entity translation key, with an mdi default and state icons."""
    assert translation_key in STRINGS["entity"][platform]
    assert icons["default"].startswith("mdi:")
    for state, icon in icons.get("state", {}).items():
        assert icon.startswith("mdi:"), state
        assert icon != icons["default"], state


def test_the_playing_sensor_shows_stop_while_nothing_plays() -> None:
    """The original Restore's Playing sensor reads "none" when idle."""
    assert ICONS["entity"]["sensor"]["playing"]["state"] == {"none": "mdi:stop-circle-outline"}


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_brand_icons_are_square_pngs(name: str, size: int) -> None:
    """The brand icons Home Assistant shows for the integration are the expected PNGs."""
    header = (INTEGRATION / "brand" / name).read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = int.from_bytes(header[16:20]), int.from_bytes(header[20:24])
    assert (width, height) == (size, size)
