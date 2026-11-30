"""Binärsensoren: Überfällig und Nachbestellen (je Person)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MedConfigEntry
from .entity import MedEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: MedConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    async_add_entities([OverdueBinary(m), RefillBinary(m)])


class OverdueBinary(MedEntity, BinarySensorEntity):
    _attr_name = "Überfällig"
    _attr_icon = "mdi:pill-off"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, manager) -> None:
        super().__init__(manager, "ueberfaellig")

    @property
    def is_on(self) -> bool:
        return bool(self.manager.overview()["ueberfaellig"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**self._base_attrs(), "medikamente": self.manager.overview()["ueberfaellig"]}


class RefillBinary(MedEntity, BinarySensorEntity):
    _attr_name = "Nachbestellen"
    _attr_icon = "mdi:cart-arrow-down"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, manager) -> None:
        super().__init__(manager, "nachbestellen")

    def _liste(self) -> list[str]:
        return [m["name"] for s, m in self.manager.meds.items() if self.manager.warnung(s)]

    @property
    def is_on(self) -> bool:
        return bool(self._liste())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**self._base_attrs(), "medikamente": self._liste()}
