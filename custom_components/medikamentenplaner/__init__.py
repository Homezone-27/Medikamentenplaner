"""Medikamentenplaner für Home Assistant.

Ein Konfigurationseintrag = eine Person mit bis zu 10 Medikamenten.
"""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import Event, HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import (
    ACTION_PREFIX,
    CARD_FILE,
    DOMAIN,
    FRONTEND_URL,
    MAX_SLOTS,
    PLATFORMS,
    QUELLE_APP,
    QUELLE_AUTOMATION,
    QUELLE_DASHBOARD,
    ST_AUSGELASSEN,
    ST_GENOMMEN,
    VERSION,
    ZEITEN,
)
from .manager import MedicationManager

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type MedConfigEntry = ConfigEntry[MedicationManager]

ATTR_ENTRY = "config_entry_id"
ATTR_PLATZ = "platz"
ATTR_ZEIT = "zeit"
ATTR_MODUS = "modus"
ATTR_QUELLE = "quelle"

_PLATZ = vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_SLOTS))
_ZEIT_AUTO = vol.In(["auto", *ZEITEN])
_MODUS = vol.In([ST_GENOMMEN, ST_AUSGELASSEN])

SCHEMAS = {
    "einnehmen": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Required(ATTR_PLATZ): _PLATZ,
            vol.Optional(ATTR_ZEIT, default="auto"): _ZEIT_AUTO,
            vol.Optional(ATTR_MODUS, default=ST_GENOMMEN): _MODUS,
            vol.Optional(ATTR_QUELLE): cv.string,
        }
    ),
    "alle_einnehmen": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Optional(ATTR_ZEIT, default="auto"): _ZEIT_AUTO,
            vol.Optional(ATTR_MODUS, default=ST_GENOMMEN): _MODUS,
            vol.Optional(ATTR_QUELLE): cv.string,
        }
    ),
    "rueckgaengig": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Required(ATTR_PLATZ): _PLATZ,
            vol.Required(ATTR_ZEIT): vol.In(ZEITEN),
        }
    ),
    "bestand_setzen": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Required(ATTR_PLATZ): _PLATZ,
            vol.Required("wert"): vol.All(vol.Coerce(float), vol.Range(min=0)),
        }
    ),
    "auffuellen": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Required(ATTR_PLATZ): _PLATZ,
            vol.Optional("menge"): vol.All(vol.Coerce(float), vol.Range(min=0)),
        }
    ),
    "plan_senden": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Optional("empfaenger"): cv.string,
            vol.Optional("protokoll_tage", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=3650)),
        }
    ),
    "protokoll_abrufen": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Optional("tage", default=14): vol.All(vol.Coerce(int), vol.Range(min=1, max=3650)),
        }
    ),
    "erinnerung_senden": vol.Schema(
        {
            vol.Required(ATTR_ENTRY): cv.string,
            vol.Required(ATTR_ZEIT): vol.In(ZEITEN),
        }
    ),
    "bestand_pruefen": vol.Schema({vol.Required(ATTR_ENTRY): cv.string}),
}


def _manager(hass: HomeAssistant, entry_id: str) -> MedicationManager:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(f"Kein geladener Medikamentenplaner-Eintrag: {entry_id}")
    return entry.runtime_data


def _herkunft(call: ServiceCall) -> tuple[str, str | None]:
    """(Bestätigt über, Benutzer-ID) eines Dienstaufrufs."""
    user_id = call.context.user_id
    quelle = str(call.data.get(ATTR_QUELLE) or "").strip()
    return quelle or (QUELLE_DASHBOARD if user_id else QUELLE_AUTOMATION), user_id


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste, Dashboard-Karte und Push-Aktionen einmalig registrieren."""

    async def _einnehmen(call: ServiceCall) -> ServiceResponse:
        m = _manager(hass, call.data[ATTR_ENTRY])
        ok = await m.async_take(call.data[ATTR_PLATZ], call.data[ATTR_ZEIT], call.data[ATTR_MODUS], *_herkunft(call))
        return {"abgehakt": ok}

    async def _alle(call: ServiceCall) -> ServiceResponse:
        m = _manager(hass, call.data[ATTR_ENTRY])
        zeit = call.data[ATTR_ZEIT]
        n = await m.async_take_all(None if zeit == "auto" else zeit, call.data[ATTR_MODUS], *_herkunft(call))
        return {"abgehakt": n}

    async def _rueck(call: ServiceCall) -> ServiceResponse:
        m = _manager(hass, call.data[ATTR_ENTRY])
        ok = await m.async_reset_dose(call.data[ATTR_PLATZ], call.data[ATTR_ZEIT])
        return {"zurueckgesetzt": ok}

    async def _setzen(call: ServiceCall) -> None:
        await _manager(hass, call.data[ATTR_ENTRY]).async_set_stock(call.data[ATTR_PLATZ], call.data["wert"])

    async def _auffuellen(call: ServiceCall) -> None:
        await _manager(hass, call.data[ATTR_ENTRY]).async_add_stock(call.data[ATTR_PLATZ], call.data.get("menge"))

    async def _plan(call: ServiceCall) -> ServiceResponse:
        to = await _manager(hass, call.data[ATTR_ENTRY]).async_send_plan(
            call.data.get("empfaenger"), call.data["protokoll_tage"]
        )
        return {"gesendet_an": to}

    async def _erinnerung(call: ServiceCall) -> None:
        await _manager(hass, call.data[ATTR_ENTRY]).async_remind(call.data[ATTR_ZEIT], 0)

    async def _pruefen(call: ServiceCall) -> ServiceResponse:
        lines = await _manager(hass, call.data[ATTR_ENTRY]).async_stock_check(force=True)
        return {"warnungen": lines}

    async def _protokoll(call: ServiceCall) -> ServiceResponse:
        return _manager(hass, call.data[ATTR_ENTRY]).protokoll(call.data["tage"])

    optional = SupportsResponse.OPTIONAL
    hass.services.async_register(DOMAIN, "einnehmen", _einnehmen, SCHEMAS["einnehmen"], optional)
    hass.services.async_register(DOMAIN, "alle_einnehmen", _alle, SCHEMAS["alle_einnehmen"], optional)
    hass.services.async_register(DOMAIN, "rueckgaengig", _rueck, SCHEMAS["rueckgaengig"], optional)
    hass.services.async_register(DOMAIN, "bestand_setzen", _setzen, SCHEMAS["bestand_setzen"])
    hass.services.async_register(DOMAIN, "auffuellen", _auffuellen, SCHEMAS["auffuellen"])
    hass.services.async_register(DOMAIN, "plan_senden", _plan, SCHEMAS["plan_senden"], optional)
    hass.services.async_register(DOMAIN, "erinnerung_senden", _erinnerung, SCHEMAS["erinnerung_senden"])
    hass.services.async_register(DOMAIN, "bestand_pruefen", _pruefen, SCHEMAS["bestand_pruefen"], optional)

    hass.services.async_register(
        DOMAIN, "protokoll_abrufen", _protokoll, SCHEMAS["protokoll_abrufen"], SupportsResponse.ONLY
    )

    # Knöpfe in der Companion-App
    @callback
    def _on_action(event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith(f"{ACTION_PREFIX}_"):
            return
        parts = action.split("_")
        if len(parts) != 5:
            return
        _, entry_id, slot, zeit, what = parts
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED or zeit not in ZEITEN:
            return
        manager: MedicationManager = entry.runtime_data
        modus = ST_AUSGELASSEN if what.startswith("SKIP") else ST_GENOMMEN
        if what in ("TAKEALL", "SKIPALL"):
            coro = manager.async_take_all(zeit, modus, QUELLE_APP, event.context.user_id)
        else:
            coro = manager.async_take(int(slot), zeit, modus, QUELLE_APP, event.context.user_id)
        hass.async_create_task(coro, f"{DOMAIN}_push_aktion")

    hass.bus.async_listen("mobile_app_notification_action", _on_action)

    # Dashboard-Karte bereitstellen
    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL, str(Path(__file__).parent / "frontend"), False)]
        )
        add_extra_js_url(hass, f"{FRONTEND_URL}/{CARD_FILE}?v={VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MedConfigEntry) -> bool:
    manager = MedicationManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    _cleanup_entities(hass, entry, manager)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


@callback
def _cleanup_entities(hass: HomeAssistant, entry: ConfigEntry, manager: MedicationManager) -> None:
    """Entitäten von Plätzen entfernen, die nicht mehr belegt sind."""
    reg = er.async_get(hass)
    aktiv = set(manager.meds)
    for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
        rest = ent.unique_id.removeprefix(f"{entry.entry_id}_")
        slot = rest.split("_", 1)[0]
        if slot.isdigit() and int(slot) not in aktiv:
            reg.async_remove(ent.entity_id)


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MedConfigEntry) -> bool:
    entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Gespeicherte Bestände/Verlauf löschen, wenn die Person entfernt wird."""
    from homeassistant.helpers.storage import Store

    from .const import STORAGE_VERSION

    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
