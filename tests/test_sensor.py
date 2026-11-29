"""The Rest 2nd gen's charging sensor."""

from __future__ import annotations

from hatch_rest_api import RestIot
import pytest

from custom_components.ha_hatch.sensor import HatchCharging

from .conftest import FakeCoordinator, build_device

THING = "thing-charging"


@pytest.mark.parametrize(
    ("power_status", "state", "icon"),
    [
        (0, "Not Charging", "mdi:power-plug-off"),
        (3, "Charging, plugged in", "mdi:power-plug"),
        (5, "Charging, on base", "mdi:power-plug"),
        (1, None, "mdi:power-plug"),
    ],
)
def test_charging_state_and_icon(power_status: int, state: str | None, icon: str) -> None:
    """Each charging status has its label, and the icon shows when it's unplugged."""
    device, _ = build_device(RestIot, THING, "AA:BB:CC:DD:EE:30")
    device._update_local_state({"deviceInfo": {"powerStatus": power_status}})
    sensor = HatchCharging(FakeCoordinator([device]), THING)  # type: ignore[arg-type]

    assert sensor.native_value == state
    assert sensor.icon == icon
