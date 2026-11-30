"""Bestand je Medikament (direkt im Dashboard änderbar)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MedConfigEntry
from .const import M_EINHEIT
from .entity import MedEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: MedConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    async_add_entities([StockNumber(m, slot) for slot in m.meds])


class StockNumber(MedEntity, NumberEntity):
    _attr_icon = "mdi:package-variant-closed"
    _attr_native_min_value = 0
    _attr_native_max_value = 9999
    _attr_native_step = 0.25
    _attr_mode = NumberMode.BOX

    def __init__(self, manager, slot: int) -> None:
        super().__init__(manager, "bestand", slot)

    @property
    def name(self) -> str:
        return f"{self.med_name} Bestand"

    @property
    def native_unit_of_measurement(self) -> str:
        return str(self.med.get(M_EINHEIT) or "Stück")

    @property
    def native_value(self) -> float:
        return self.manager.bestand(self.slot)

    async def async_set_native_value(self, value: float) -> None:
        await self.manager.async_set_stock(self.slot, value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            **self._base_attrs(),
            "reichweite": self.manager.reichweite(self.slot),
            "leer_am": self.manager.leer_am(self.slot),
        }
