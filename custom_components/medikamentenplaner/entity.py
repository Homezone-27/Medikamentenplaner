"""Gemeinsame Basis für alle Entitäten."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, M_NAME, VERSION
from .manager import MedicationManager


class MedEntity(Entity):
    """Basis: hängt am Gerät 'Medikamente <Person>' und folgt dem Manager."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, manager: MedicationManager, key: str, slot: int | None = None) -> None:
        self.manager = manager
        self.slot = slot
        self._key = key
        uid = f"{manager.entry_id}_{slot}_{key}" if slot else f"{manager.entry_id}_{key}"
        self._attr_unique_id = uid
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=f"Medikamente {manager.person}",
            manufacturer="Medikamentenplaner",
            model="Medikamentenplan",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def med(self) -> dict[str, Any]:
        return self.manager.meds.get(self.slot or 0, {})

    @property
    def med_name(self) -> str:
        return str(self.med.get(M_NAME) or f"Platz {self.slot}")

    @property
    def _user_id(self) -> str | None:
        """Benutzer, der die Entität gerade bedient (None bei Automationen)."""
        return self._context.user_id if self._context else None

    def _base_attrs(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "medmgr_entry_id": self.manager.entry_id,
            "person": self.manager.person,
        }
        if self.slot:
            attrs["platz"] = self.slot
            attrs["medikament"] = self.med_name
        return attrs

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.manager.async_add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()
