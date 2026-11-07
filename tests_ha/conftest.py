"""Fixtures for the real-Home-Assistant suite.

Runs on Home Assistant 2026.11+ with ``pytest-homeassistant`` and, for the
2026.10 baseline, on the older ``pytest-homeassistant-custom-component``
harness: the harness import is tried in that order.
"""

from __future__ import annotations

import dataclasses

import pytest

try:
    from pytest_homeassistant.common import MockConfigEntry  # noqa: F401
except ImportError:  # Home Assistant 2026.10 harness
    from pytest_homeassistant_custom_component.common import (  # noqa: F401
        MockConfigEntry,
    )

from custom_components.ac_infinity.ac_infinity_ble.protocol import (
    parse_manufacturer_data,
)
from custom_components.ac_infinity.device import DeviceInfoEx

ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """The old harness needs this fixture; the 2026.11 one enables them itself."""
    if "enable_custom_integrations" in request._fixturemanager._arg2fixturedefs:
        request.getfixturevalue("enable_custom_integrations")


def airtap_service_data() -> dict:
    """What a stored config entry holds for a type-6 (Airtap) controller."""
    data = bytearray(27)
    data[6:11] = b"12345"
    data[11] = 1  # version
    data[12] = 6  # device type: Airtap
    data[13] = 0x40  # degree display
    return dataclasses.asdict(
        DeviceInfoEx.create(parse_manufacturer_data(bytes(data)))
    )
