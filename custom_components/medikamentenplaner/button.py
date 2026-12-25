"""Knöpfe: Einnehmen, Packung auffüllen, alle genommen, Plan senden."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MedConfigEntry
from .const import CONF_EMAIL_AKTIV, M_PACKUNG, QUELLE_TASTE
from .entity import MedEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: MedConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    ents: list[ButtonEntity] = [TakeAllButton(m)]
    if m.opts.get(CONF_EMAIL_AKTIV):
        ents.append(SendPlanButton(m))
    for slot, med in m.meds.items():
        ents.append(TakeButton(m, slot))
        if float(med.get(M_PACKUNG) or 0) > 0:
            ents.append(RefillButton(m, slot))
    async_add_entities(ents)


class TakeButton(MedEntity, ButtonEntity):
    """Hakt die älteste fällige Dosis ab."""

    _attr_icon = "mdi:check-circle-outline"

    def __init__(self, manager, slot: int) -> None:
        super().__init__(manager, "einnehmen", slot)

    @property
    def name(self) -> str:
        return f"{self.med_name} einnehmen"

    async def async_press(self) -> None:
        await self.manager.async_take(self.slot, quelle=QUELLE_TASTE, user_id=self._user_id)


class RefillButton(MedEntity, ButtonEntity):
    _attr_icon = "mdi:package-variant-plus"

    def __init__(self, manager, slot: int) -> None:
        super().__init__(manager, "packung", slot)

    @property
    def name(self) -> str:
        return f"{self.med_name} Packung auffüllen"

    async def async_press(self) -> None:
        await self.manager.async_add_stock(self.slot)


class TakeAllButton(MedEntity, ButtonEntity):
    _attr_icon = "mdi:check-all"
    _attr_name = "Alle fälligen genommen"

    def __init__(self, manager) -> None:
        super().__init__(manager, "alle_einnehmen")

    async def async_press(self) -> None:
        await self.manager.async_take_all(None, quelle=QUELLE_TASTE, user_id=self._user_id)


class SendPlanButton(MedEntity, ButtonEntity):
    _attr_icon = "mdi:file-send-outline"
    _attr_name = "Plan per E-Mail senden"

    def __init__(self, manager) -> None:
        super().__init__(manager, "plan_senden")

    async def async_press(self) -> None:
        await self.manager.async_send_plan()
