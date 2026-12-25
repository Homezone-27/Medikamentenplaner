"""Sensoren: Übersicht, nächste Einnahme, Status und Reichweite je Medikament."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import MedConfigEntry
from .const import (
    ST_AUSGELASSEN,
    ST_GENOMMEN,
    ST_KEINE,
    ST_OFFEN,
    ST_SPAETER,
    ST_UEBERFAELLIG,
    ZEITEN,
)
from .entity import MedEntity
from .logic import fmt_dose

STATUS_TEXT = {
    ST_UEBERFAELLIG: "Überfällig",
    ST_OFFEN: "Fällig",
    ST_SPAETER: "Später fällig",
    "erledigt": "Erledigt",
    ST_KEINE: "Heute keine",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: MedConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    ents: list[SensorEntity] = [OverviewSensor(m), NextDoseSensor(m)]
    for slot in m.meds:
        ents += [StatusSensor(m, slot), RangeSensor(m, slot)]
    async_add_entities(ents)


class OverviewSensor(MedEntity, SensorEntity):
    """Zentrale Übersicht – Datenquelle für die Dashboard-Karte."""

    _attr_icon = "mdi:pill-multiple"
    _attr_name = "Übersicht"
    _attr_native_unit_of_measurement = "offen"
    _unrecorded_attributes = frozenset(
        {"zeiten", "medikamente", "offen", "ueberfaellig", "naechste_medikamente", "plan_empfaenger", "verlauf_stand"}
    )

    def __init__(self, manager) -> None:
        super().__init__(manager, "uebersicht")

    @property
    def native_value(self) -> int:
        return len(self.manager.overview()["offen"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.manager.overview()


class NextDoseSensor(MedEntity, SensorEntity):
    _attr_icon = "mdi:clock-outline"
    _attr_name = "Nächste Einnahme"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, manager) -> None:
        super().__init__(manager, "naechste_einnahme")

    @property
    def native_value(self) -> datetime | None:
        ov = self.manager.overview()
        val = ov.get("naechste_einnahme")
        return dt_util.parse_datetime(val) if val else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**self._base_attrs(), "medikamente": self.manager.overview()["naechste_medikamente"]}


class StatusSensor(MedEntity, SensorEntity):
    """Tagesstatus eines Medikaments."""

    _attr_icon = "mdi:pill"

    def __init__(self, manager, slot: int) -> None:
        super().__init__(manager, "status", slot)

    @property
    def name(self) -> str:
        return f"{self.med_name} Status"

    def _states(self) -> dict[str, str]:
        return {z: self.manager.status(self.slot, z) for z in ZEITEN}

    @property
    def native_value(self) -> str:
        st = self._states().values()
        if ST_UEBERFAELLIG in st:
            key = ST_UEBERFAELLIG
        elif ST_OFFEN in st:
            key = ST_OFFEN
        elif ST_SPAETER in st:
            key = ST_SPAETER
        elif any(s in (ST_GENOMMEN, ST_AUSGELASSEN) for s in st):
            key = "erledigt"
        else:
            key = ST_KEINE
        return STATUS_TEXT[key]

    @property
    def icon(self) -> str:
        val = self.native_value
        return {
            "Überfällig": "mdi:pill-off",
            "Fällig": "mdi:alarm",
            "Erledigt": "mdi:check-circle",
        }.get(val, "mdi:pill")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        med = self.med
        attrs = self._base_attrs()
        for z, s in self._states().items():
            attrs[z] = s
            attrs[f"{z}_dosis"] = fmt_dose(float(med.get(z) or 0))
        attrs["letzte_aktion"] = self.manager.letzte_einnahme(self.slot)
        return attrs


class RangeSensor(MedEntity, SensorEntity):
    _attr_icon = "mdi:calendar-clock"
    _attr_native_unit_of_measurement = "Tage"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager, slot: int) -> None:
        super().__init__(manager, "reichweite", slot)

    @property
    def name(self) -> str:
        return f"{self.med_name} Reichweite"

    @property
    def native_value(self) -> int | None:
        return self.manager.reichweite(self.slot)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            **self._base_attrs(),
            "bestand": self.manager.bestand(self.slot),
            "leer_am": self.manager.leer_am(self.slot),
            "nachbestellen": self.manager.warnung(self.slot),
        }
