"""The integration against real Home Assistant (2026.10 and 2026.11).

The fast suite in ``tests/`` fakes the homeassistant package, so it cannot see
changes in Home Assistant itself. These tests set the integration up for real,
with only the Bluetooth link faked, and check the two things 2026.11 changed
for a custom integration that holds a BLE connection:

* ``DeviceInfo`` became a dataclass: every entity must still produce a device.
* An entity_id change is applied in place: the entities must opt in, and the
  rename must not tear down or re-create the held link.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from bleak.backends.device import BLEDevice
from homeassistant.const import CONF_ADDRESS, CONF_SERVICE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity as entity_helper
from homeassistant.helpers import entity_registry as er

from custom_components.ac_infinity import sensor as sensor_module
from custom_components.ac_infinity.const import CONF_HOLD_CONNECTION, DOMAIN
from custom_components.ac_infinity.device import ACInfinityDevice

from .conftest import ADDRESS, MockConfigEntry, airtap_service_data


@pytest.fixture
async def entry(hass: HomeAssistant, enable_bluetooth: None):
    """A loaded config entry for one Airtap, its BLE link faked."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        title="Test Airtap",
        data={CONF_ADDRESS: ADDRESS, CONF_SERVICE_DATA: airtap_service_data()},
        options={CONF_HOLD_CONNECTION: False},
    )
    config_entry.add_to_hass(hass)
    ble_device = BLEDevice(ADDRESS, "AIRTAP-12345", {})
    with (
        patch(
            "homeassistant.components.bluetooth.async_ble_device_from_address",
            return_value=ble_device,
        ),
        patch("custom_components.ac_infinity.STARTUP_BUDGET", 0.01),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        yield config_entry
        await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()


async def test_every_platform_creates_the_one_device(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Each entity's DeviceInfo lands on a single Bluetooth-addressed device."""
    ent_reg = er.async_get(hass)
    entities = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert {e.domain for e in entities} >= {"fan", "sensor", "number", "select", "switch"}

    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert (dr.CONNECTION_BLUETOOTH, ADDRESS) in device.connections
    assert device.manufacturer == "AC Infinity"
    assert device.name
    assert {e.device_id for e in entities} == {device.id}


async def test_entity_id_change_keeps_the_link_and_the_state(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Renaming an entity must never touch the held BLE link.

    On 2026.11 the entity is updated in place; on 2026.10 it is removed and
    added again. Either way the controller object is the one built at setup,
    nothing stops the hold or disconnects, and the state moves to the new id.
    """
    ent_reg = er.async_get(hass)
    connection = next(
        e
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.unique_id.endswith("_connection")
    )
    assert hass.states.get(connection.entity_id) is not None

    controller = entry.runtime_data.device if hasattr(entry, "runtime_data") else None
    controller = controller or hass.data[DOMAIN][entry.entry_id].device
    with (
        patch.object(ACInfinityDevice, "async_stop_hold") as stop_hold,
        patch.object(ACInfinityDevice, "stop") as stop,
        patch.object(
            sensor_module.ConnectionSensor,
            "async_added_to_hass",
            autospec=True,
            side_effect=sensor_module.ConnectionSensor.async_added_to_hass,
        ) as added,
    ):
        new_id = "sensor.renamed_link"
        ent_reg.async_update_entity(connection.entity_id, new_entity_id=new_id)
        await hass.async_block_till_done()

        stop_hold.assert_not_called()
        stop.assert_not_called()
        if hasattr(entity_helper, "_entity_class_requires_readd"):
            # 2026.11+: changed in place, the add hook is not run again.
            added.assert_not_called()
        else:
            added.assert_called_once()

    assert hass.states.get(new_id) is not None
    assert hass.states.get(connection.entity_id) is None
    assert hass.data[DOMAIN][entry.entry_id].device is controller


def test_no_entity_class_needs_a_remove_and_add_for_a_rename() -> None:
    """Every entity class opts in to in-place entity_id changes (2026.11+)."""
    requires_readd = getattr(entity_helper, "_entity_class_requires_readd", None)
    if requires_readd is None:
        pytest.skip("Home Assistant before 2026.11 always removes and re-adds")

    from custom_components.ac_infinity import fan, number, select, switch

    classes = [
        cls
        for module in (fan, number, select, sensor_module, switch)
        for cls in vars(module).values()
        if isinstance(cls, type)
        and issubclass(cls, entity_helper.Entity)
        and cls.__module__ == module.__name__
    ]
    assert classes
    offenders = [cls.__name__ for cls in classes if requires_readd(cls)]
    assert offenders == []


async def test_options_flow_form_has_a_step_id(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Flow results must carry step_id (a warning now, an error from 2027.5)."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    assert result["step_id"] == "init"
