"""Empfänger für den Medikationsplan (im Dashboard änderbar)."""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MedConfigEntry
from .const import CONF_EMAIL_AKTIV, CONF_EMPFAENGER_PLAN
from .entity import MedEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: MedConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    if m.opts.get(CONF_EMAIL_AKTIV):
        async_add_entities([PlanRecipientText(m)])


class PlanRecipientText(MedEntity, TextEntity):
    """Leer = Standard-Empfänger aus den Optionen."""

    _attr_icon = "mdi:email-outline"
    _attr_name = "Plan-Empfänger"
    _attr_mode = TextMode.TEXT
    _attr_native_max = 255

    def __init__(self, manager) -> None:
        super().__init__(manager, "plan_empfaenger")

    @property
    def native_value(self) -> str:
        return self.manager.plan_empfaenger

    @property
    def extra_state_attributes(self) -> dict:
        return {
            **self._base_attrs(),
            "standard": str(self.manager.opts.get(CONF_EMPFAENGER_PLAN) or ""),
        }

    async def async_set_value(self, value: str) -> None:
        await self.manager.async_set_plan_empfaenger(value)
