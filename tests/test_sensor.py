"""The Rest 2nd gen's charging sensor."""

from __future__ import annotations

from hatch_rest_api import RestIot
from homeassistant.components.sensor import SensorDeviceClass
import pytest

from custom_components.ha_hatch.sensor import HatchCharging

from .conftest import FakeCoordinator, build_device

THING = "thing-charging"


@pytest.mark.parametrize(
    ("power_status", "state"),
    [
        (0, "not_charging"),
        (3, "charging_plugged_in"),
        (5, "charging_on_base"),
        (1, None),
    ],
)
def test_charging_state(power_status: int, state: str | None) -> None:
    """Each charging status is one of the sensor's options; an unknown one has no state."""
    device, _ = build_device(RestIot, THING, "AA:BB:CC:DD:EE:30")
    device._update_local_state({"deviceInfo": {"powerStatus": power_status}})
    sensor = HatchCharging(FakeCoordinator([device]), THING)  # type: ignore[arg-type]

    assert sensor.device_class is SensorDeviceClass.ENUM
    assert sensor.translation_key == "charging_status"
    assert sensor.native_value == state
    assert state is None or state in (sensor.options or [])
