"""Einrichtung (eine Person je Eintrag) und Optionsdialog."""

from __future__ import annotations

import copy
import uuid
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel
from homeassistant.util import slugify

from .const import (
    CONF_ABSENDER,
    CONF_ABSENDER_NAME,
    CONF_AB,
    CONF_ANTWORT_AN,
    CONF_EMAIL_AKTIV,
    CONF_EMPFAENGER_ERINNERUNG,
    CONF_EMPFAENGER_PLAN,
    CONF_ERINNERUNG,
    CONF_GEBURTSDATUM,
    CONF_IMPORT,
    CONF_KANAL_DASHBOARD,
    CONF_KANAL_EMAIL,
    CONF_MAX_WIEDERHOLUNGEN,
    CONF_MEDS,
    CONF_NACHBESTELL_ZEIT,
    CONF_NACHBESTELLUNG,
    CONF_NOTIFY_DIENSTE,
    CONF_NOTIFY_ENTITAETEN,
    CONF_OVERLAY_AKTUALISIEREN,
    CONF_PERSON,
    CONF_PROTOKOLL_AUFBEWAHREN,
    CONF_QUELLE_SPEICHERN,
    CONF_SAMMELNACHRICHT,
    CONF_SMTP_BENUTZER,
    CONF_SMTP_PASSWORT,
    CONF_SMTP_PORT,
    CONF_SMTP_SERVER,
    CONF_SMTP_VERSCHLUESSELUNG,
    CONF_TAGESBEGINN,
    CONF_WIEDERHOLUNG,
    DEFAULT_MED,
    DEFAULT_OPTIONS,
    DOMAIN,
    M_EINHEIT,
    M_HINWEIS,
    M_NAME,
    M_PACKUNG,
    M_STAERKE,
    M_WARNSCHWELLE,
    M_WOCHENTAGE,
    MAX_SLOTS,
    WOCHENTAG_LABEL,
    WOCHENTAGE,
    ZEITEN,
)
from .mailer import MailError, test_login

EINHEITEN = ["Stück", "Tablette", "Kapsel", "Hub", "Tropfen", "ml", "Beutel", "Einheit"]
IMPORT_ZEITEN = ["morgens", "mittags", "abends"]


def _num(min_v: float, max_v: float, step: float, unit: str | None = None) -> sel.NumberSelector:
    cfg = sel.NumberSelectorConfig(min=min_v, max=max_v, step=step, mode=sel.NumberSelectorMode.BOX)
    if unit:
        cfg["unit_of_measurement"] = unit
    return sel.NumberSelector(cfg)


TEXT = sel.TextSelector()
TIME = sel.TimeSelector()
BOOL = sel.BooleanSelector()
EMAIL = sel.TextSelector(sel.TextSelectorConfig(type=sel.TextSelectorType.EMAIL))


def parse_geburtsdatum(value: Any) -> str | None:
    """'25.05.1978', '25.5.78', '1978-05-25' -> '1978-05-25'. Leer -> ''. Ungültig -> None."""
    from datetime import date, datetime

    raw = str(value or "").strip()
    if not raw:
        return ""
    raw = raw.replace("/", ".").replace("-", "-").replace(" ", "")
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%d%m%Y"):
        try:
            d = datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
        if fmt == "%d.%m.%y" and d > date.today():
            d = d.replace(year=d.year - 100)
        if date(1900, 1, 1) <= d <= date.today():
            return d.isoformat()
        return None
    return None


def format_geburtsdatum(iso: str | None) -> str:
    from datetime import datetime

    try:
        return datetime.strptime(str(iso or ""), "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return str(iso or "")


GEB_FIELD = sel.TextSelector(
    sel.TextSelectorConfig(type=sel.TextSelectorType.TEXT, autocomplete="bday", suffix="TT.MM.JJJJ")
)


def _legacy_helpers_present(hass: HomeAssistant) -> bool:
    return hass.states.get("input_text.med_1_name") is not None


def _import_from_helpers(hass: HomeAssistant) -> tuple[dict[str, Any], dict[str, float]]:
    """Medikamente/Zeiten aus den bisherigen Helfern med_1 … med_6 übernehmen."""

    def st(eid: str) -> str:
        s = hass.states.get(eid)
        return s.state if s and s.state not in ("unknown", "unavailable") else ""

    def num(eid: str) -> float:
        try:
            return float(st(eid) or 0)
        except ValueError:
            return 0.0

    opts: dict[str, Any] = {CONF_MEDS: {}}
    bestand: dict[str, float] = {}
    for i in range(1, MAX_SLOTS + 1):
        name = st(f"input_text.med_{i}_name").strip()
        if not name:
            continue
        med = copy.deepcopy(DEFAULT_MED)
        med[M_NAME] = name
        for z in IMPORT_ZEITEN:
            med[z] = num(f"input_number.med_{i}_{z}")
        opts[CONF_MEDS][str(i)] = med
        bestand[str(i)] = num(f"input_number.med_{i}_bestand")
    for z in IMPORT_ZEITEN:
        val = st(f"input_datetime.med_erinnerung_{z}")
        if val:
            opts[f"{z}_{CONF_ERINNERUNG}"] = val if val.count(":") == 2 else f"{val}:00"
    return opts, bestand


class MedicationConfigFlow(ConfigFlow, domain=DOMAIN):
    """Eine Person anlegen."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            person = str(user_input.get(CONF_PERSON) or "").strip()
            if not user_input.get("haftung"):
                errors["haftung"] = "haftung_required"
            elif not person:
                errors[CONF_PERSON] = "name_required"
            elif parse_geburtsdatum(user_input.get(CONF_GEBURTSDATUM)) is None:
                errors[CONF_GEBURTSDATUM] = "invalid_date"
            else:
                await self.async_set_unique_id(slugify(person))
                self._abort_if_unique_id_configured()
                data = {
                    CONF_PERSON: person,
                    CONF_GEBURTSDATUM: parse_geburtsdatum(user_input.get(CONF_GEBURTSDATUM)),
                }
                options = copy.deepcopy(DEFAULT_OPTIONS)
                options.pop(CONF_PERSON, None)
                if user_input.get(CONF_IMPORT):
                    imported, bestand = _import_from_helpers(self.hass)
                    options.update(imported)
                    data["import_bestand"] = bestand
                return self.async_create_entry(title=person, data=data, options=options)

        schema: dict[Any, Any] = {
            vol.Required(CONF_PERSON): TEXT,
            vol.Optional(CONF_GEBURTSDATUM): GEB_FIELD,
        }
        if _legacy_helpers_present(self.hass) and not self._async_current_entries():
            schema[vol.Optional(CONF_IMPORT, default=False)] = BOOL
        schema[vol.Required("haftung", default=False)] = BOOL
        data_schema = vol.Schema(schema)
        if user_input is not None:
            data_schema = self.add_suggested_values_to_schema(
                data_schema, {k: v for k, v in user_input.items() if k != "haftung"}
            )
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MedicationOptionsFlow()


class MedicationOptionsFlow(OptionsFlow):
    """Menügeführte Einstellungen einer Person."""

    def __init__(self) -> None:
        self._opts: dict[str, Any] = {}
        self._slot: int = 1
        self._bestand: dict[int, float] = {}
        self._pending: dict[str, float] = {}  # in diesem Dialog gesetzte Bestände

    def _ensure(self) -> None:
        if not self._opts:
            base = {**DEFAULT_OPTIONS, **self.config_entry.data, **self.config_entry.options}
            base.pop("import_bestand", None)
            base.pop("bestand_update", None)  # alte, bereits übernommene Werte nicht erneut anwenden
            self._opts = copy.deepcopy(base)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._ensure()
        return self.async_show_menu(
            step_id="init",
            menu_options=["medikamente", "zeiten", "benachrichtigung", "protokoll", "email", "person", "speichern"],
        )

    # ------------------------------------------------------------- Speichern

    async def _persist(self) -> None:
        """Änderungen sofort dauerhaft speichern (Integration lädt neu)."""
        for k, v in self._bestand.items():
            self._pending[str(k)] = float(v)
        if self._bestand:
            # Wird beim (Neu-)Laden der Integration genau einmal übernommen
            self._opts["bestand_update"] = {
                "id": uuid.uuid4().hex,
                "werte": dict(self._pending),
            }
        self._bestand.clear()
        person = str(self._opts.get(CONF_PERSON) or "").strip()
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            title=person or self.config_entry.title,
            options=copy.deepcopy(self._opts),
        )

    async def async_step_speichern(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self._persist()
        return self.async_create_entry(data=copy.deepcopy(self._opts))

    # ------------------------------------------------------------- Person

    async def async_step_person(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input.get(CONF_PERSON) or "").strip()
            geb = parse_geburtsdatum(user_input.get(CONF_GEBURTSDATUM))
            if not name:
                errors[CONF_PERSON] = "name_required"
            elif geb is None:
                errors[CONF_GEBURTSDATUM] = "invalid_date"
            else:
                self._opts[CONF_PERSON] = name
                self._opts[CONF_GEBURTSDATUM] = geb
                await self._persist()
                return await self.async_step_init()
        schema = vol.Schema({vol.Required(CONF_PERSON): TEXT, vol.Optional(CONF_GEBURTSDATUM): GEB_FIELD})
        sugg = {CONF_PERSON: self._opts.get(CONF_PERSON, "")}
        if self._opts.get(CONF_GEBURTSDATUM):
            sugg[CONF_GEBURTSDATUM] = format_geburtsdatum(self._opts[CONF_GEBURTSDATUM])
        if user_input is not None:
            sugg.update({k: v for k, v in user_input.items() if v})
        return self.async_show_form(
            step_id="person", data_schema=self.add_suggested_values_to_schema(schema, sugg), errors=errors
        )

    # ------------------------------------------------------------- Medikamente

    async def async_step_medikamente(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input["platz"] == "zurueck":
                return await self.async_step_init()
            self._slot = int(user_input["platz"])
            return await self.async_step_medikament()
        meds = self._opts.get(CONF_MEDS) or {}
        options = [sel.SelectOptionDict(value="zurueck", label="✓ Fertig – zurück zum Menü")]
        for i in range(1, MAX_SLOTS + 1):
            med = meds.get(str(i)) or {}
            name = str(med.get(M_NAME) or "").strip()
            if name:
                dosen = " - ".join(
                    f"{float(med.get(z) or 0):g}".replace(".", ",") for z in ZEITEN
                )
                label = f"Platz {i}: {name} ({dosen})"
            else:
                label = f"Platz {i}: – frei –"
            options.append(sel.SelectOptionDict(value=str(i), label=label))
        frei = next(
            (str(i) for i in range(1, MAX_SLOTS + 1) if not str((meds.get(str(i)) or {}).get(M_NAME) or "").strip()),
            "zurueck",
        )
        schema = vol.Schema(
            {
                vol.Required("platz", default=frei): sel.SelectSelector(
                    sel.SelectSelectorConfig(options=options, mode=sel.SelectSelectorMode.LIST)
                )
            }
        )
        return self.async_show_form(step_id="medikamente", data_schema=schema)

    async def async_step_medikament(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        key = str(self._slot)
        meds: dict[str, Any] = self._opts.setdefault(CONF_MEDS, {})
        if user_input is not None:
            if user_input.get("entfernen"):
                meds.pop(key, None)
                self._bestand.pop(self._slot, None)
                await self._persist()
                return await self.async_step_medikamente()
            name = str(user_input.get(M_NAME) or "").strip()
            if not name:
                errors[M_NAME] = "name_required"
            elif not any(float(user_input.get(z) or 0) > 0 for z in ZEITEN):
                errors["base"] = "dose_required"
            elif not user_input.get(M_WOCHENTAGE):
                errors[M_WOCHENTAGE] = "weekday_required"
            else:
                meds[key] = {
                    M_NAME: name,
                    M_STAERKE: str(user_input.get(M_STAERKE) or "").strip(),
                    M_HINWEIS: str(user_input.get(M_HINWEIS) or "").strip(),
                    M_EINHEIT: str(user_input.get(M_EINHEIT) or "Stück").strip() or "Stück",
                    **{z: float(user_input.get(z) or 0) for z in ZEITEN},
                    M_WOCHENTAGE: [t for t in WOCHENTAGE if t in user_input[M_WOCHENTAGE]],
                    M_PACKUNG: float(user_input.get(M_PACKUNG) or 0),
                    M_WARNSCHWELLE: int(user_input.get(M_WARNSCHWELLE) or 0),
                }
                if user_input.get("bestand") is not None:
                    self._bestand[self._slot] = float(user_input["bestand"])
                await self._persist()
                return await self.async_step_medikamente()

        current = {**DEFAULT_MED, **(meds.get(key) or {})}
        schema = vol.Schema(
            {
                vol.Required(M_NAME): TEXT,
                vol.Optional(M_STAERKE): TEXT,
                vol.Optional(M_EINHEIT): sel.SelectSelector(
                    sel.SelectSelectorConfig(
                        options=EINHEITEN, custom_value=True, mode=sel.SelectSelectorMode.DROPDOWN
                    )
                ),
                **{vol.Optional(z): _num(0, 20, 0.25) for z in ZEITEN},
                vol.Required(M_WOCHENTAGE): sel.SelectSelector(
                    sel.SelectSelectorConfig(
                        options=[sel.SelectOptionDict(value=t, label=WOCHENTAG_LABEL[t]) for t in WOCHENTAGE],
                        multiple=True,
                        mode=sel.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(M_HINWEIS): TEXT,
                vol.Optional("bestand"): _num(0, 9999, 0.25),
                vol.Optional(M_PACKUNG): _num(0, 1000, 1),
                vol.Optional(M_WARNSCHWELLE): _num(0, 365, 1, "Tage"),
                vol.Optional("entfernen", default=False): BOOL,
            }
        )
        felder = {M_NAME, M_STAERKE, M_EINHEIT, M_HINWEIS, M_WOCHENTAGE, M_PACKUNG, M_WARNSCHWELLE, *ZEITEN}
        sugg = {k: v for k, v in current.items() if k in felder and v not in (None, "")}
        for k in (M_PACKUNG, M_WARNSCHWELLE, *ZEITEN):
            if k in sugg:
                try:
                    sugg[k] = float(sugg[k])
                except (TypeError, ValueError):
                    sugg.pop(k)
        manager = getattr(self.config_entry, "runtime_data", None)
        pending = self._pending
        if self._slot in self._bestand:
            sugg["bestand"] = self._bestand[self._slot]
        elif key in pending:
            sugg["bestand"] = pending[key]
        elif manager is not None and key in (self.config_entry.options.get(CONF_MEDS) or {}):
            sugg["bestand"] = manager.bestand(self._slot)
        if user_input is not None:
            sugg.update({k: v for k, v in user_input.items() if v not in (None, "")})
        return self.async_show_form(
            step_id="medikament",
            data_schema=self.add_suggested_values_to_schema(schema, sugg),
            errors=errors,
            description_placeholders={"platz": key},
        )

    # ------------------------------------------------------------- Zeiten

    async def async_step_zeiten(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        fields = [CONF_TAGESBEGINN] + [f"{z}_{s}" for z in ZEITEN for s in (CONF_AB, CONF_ERINNERUNG)]
        if user_input is not None:
            for f in fields:
                if user_input.get(f):
                    self._opts[f] = user_input[f]
            await self._persist()
            return await self.async_step_init()
        schema = vol.Schema({vol.Required(f): TIME for f in fields})
        return self.async_show_form(
            step_id="zeiten",
            data_schema=self.add_suggested_values_to_schema(schema, {f: self._opts.get(f) for f in fields}),
        )

    # ------------------------------------------------------------- Benachrichtigung

    async def async_step_benachrichtigung(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        keys = [
            CONF_KANAL_DASHBOARD,
            CONF_NOTIFY_DIENSTE,
            CONF_NOTIFY_ENTITAETEN,
            CONF_OVERLAY_AKTUALISIEREN,
            CONF_SAMMELNACHRICHT,
            CONF_KANAL_EMAIL,
            CONF_WIEDERHOLUNG,
            CONF_MAX_WIEDERHOLUNGEN,
            CONF_NACHBESTELLUNG,
            CONF_NACHBESTELL_ZEIT,
        ]
        if user_input is not None:
            self._opts[CONF_NOTIFY_DIENSTE] = user_input.get(CONF_NOTIFY_DIENSTE) or []
            self._opts[CONF_NOTIFY_ENTITAETEN] = user_input.get(CONF_NOTIFY_ENTITAETEN) or []
            for k in (
                CONF_KANAL_DASHBOARD,
                CONF_OVERLAY_AKTUALISIEREN,
                CONF_SAMMELNACHRICHT,
                CONF_KANAL_EMAIL,
                CONF_NACHBESTELLUNG,
            ):
                self._opts[k] = bool(user_input.get(k))
            self._opts[CONF_WIEDERHOLUNG] = int(user_input.get(CONF_WIEDERHOLUNG) or 0)
            self._opts[CONF_MAX_WIEDERHOLUNGEN] = int(user_input.get(CONF_MAX_WIEDERHOLUNGEN) or 0)
            if user_input.get(CONF_NACHBESTELL_ZEIT):
                self._opts[CONF_NACHBESTELL_ZEIT] = user_input[CONF_NACHBESTELL_ZEIT]
            await self._persist()
            return await self.async_step_init()

        dienste = sorted(
            s
            for s in self.hass.services.async_services_for_domain("notify")
            if s not in ("send_message", "persistent_notification")
        )
        for s in self._opts.get(CONF_NOTIFY_DIENSTE) or []:
            if s not in dienste:
                dienste.append(s)
        schema = vol.Schema(
            {
                vol.Optional(CONF_KANAL_DASHBOARD): BOOL,
                vol.Optional(CONF_NOTIFY_DIENSTE): sel.SelectSelector(
                    sel.SelectSelectorConfig(
                        options=[sel.SelectOptionDict(value=s, label=f"notify.{s}") for s in dienste],
                        multiple=True,
                        custom_value=True,
                        mode=sel.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_SAMMELNACHRICHT): BOOL,
                vol.Optional(CONF_NOTIFY_ENTITAETEN): sel.EntitySelector(
                    sel.EntitySelectorConfig(domain="notify", multiple=True)
                ),
                vol.Optional(CONF_OVERLAY_AKTUALISIEREN): BOOL,
                vol.Optional(CONF_KANAL_EMAIL): BOOL,
                vol.Optional(CONF_WIEDERHOLUNG): _num(0, 240, 5, "min"),
                vol.Optional(CONF_MAX_WIEDERHOLUNGEN): _num(0, 10, 1),
                vol.Optional(CONF_NACHBESTELLUNG): BOOL,
                vol.Optional(CONF_NACHBESTELL_ZEIT): TIME,
            }
        )
        return self.async_show_form(
            step_id="benachrichtigung",
            data_schema=self.add_suggested_values_to_schema(schema, {k: self._opts.get(k) for k in keys}),
        )

    # ------------------------------------------------------------- Einnahme-Protokoll

    async def async_step_protokoll(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        keys = (CONF_QUELLE_SPEICHERN, CONF_PROTOKOLL_AUFBEWAHREN)
        if user_input is not None:
            self._opts[CONF_QUELLE_SPEICHERN] = bool(user_input.get(CONF_QUELLE_SPEICHERN))
            self._opts[CONF_PROTOKOLL_AUFBEWAHREN] = int(user_input.get(CONF_PROTOKOLL_AUFBEWAHREN) or 365)
            await self._persist()
            return await self.async_step_init()
        schema = vol.Schema(
            {
                vol.Optional(CONF_QUELLE_SPEICHERN): BOOL,
                vol.Required(CONF_PROTOKOLL_AUFBEWAHREN): _num(30, 3650, 1, "Tage"),
            }
        )
        return self.async_show_form(
            step_id="protokoll",
            data_schema=self.add_suggested_values_to_schema(schema, {k: self._opts.get(k) for k in keys}),
        )

    # ------------------------------------------------------------- E-Mail

    async def async_step_email(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        text_keys = [
            CONF_SMTP_SERVER,
            CONF_SMTP_BENUTZER,
            CONF_ABSENDER,
            CONF_ABSENDER_NAME,
            CONF_ANTWORT_AN,
            CONF_EMPFAENGER_PLAN,
            CONF_EMPFAENGER_ERINNERUNG,
        ]
        if user_input is not None:
            new = dict(self._opts)
            new[CONF_EMAIL_AKTIV] = bool(user_input.get(CONF_EMAIL_AKTIV))
            for k in text_keys:
                new[k] = str(user_input.get(k) or "").strip()
            new[CONF_SMTP_PORT] = int(user_input.get(CONF_SMTP_PORT) or 587)
            new[CONF_SMTP_VERSCHLUESSELUNG] = user_input.get(CONF_SMTP_VERSCHLUESSELUNG) or "starttls"
            if user_input.get(CONF_SMTP_PASSWORT):
                new[CONF_SMTP_PASSWORT] = user_input[CONF_SMTP_PASSWORT]
            if new[CONF_EMAIL_AKTIV]:
                if not new[CONF_SMTP_SERVER]:
                    errors[CONF_SMTP_SERVER] = "server_required"
                elif "@" not in (new[CONF_ABSENDER] or new[CONF_SMTP_BENUTZER]):
                    errors[CONF_ABSENDER] = "sender_required"
                else:
                    try:
                        await self.hass.async_add_executor_job(test_login, new)
                    except MailError as err:
                        errors["base"] = err.key
            if not errors:
                self._opts = new
                await self._persist()
                return await self.async_step_init()

        schema = vol.Schema(
            {
                vol.Optional(CONF_EMAIL_AKTIV): BOOL,
                vol.Optional(CONF_SMTP_SERVER): TEXT,
                vol.Optional(CONF_SMTP_PORT): _num(1, 65535, 1),
                vol.Optional(CONF_SMTP_VERSCHLUESSELUNG): sel.SelectSelector(
                    sel.SelectSelectorConfig(
                        options=[
                            sel.SelectOptionDict(value="starttls", label="STARTTLS (meist Port 587)"),
                            sel.SelectOptionDict(value="ssl", label="SSL/TLS (meist Port 465)"),
                            sel.SelectOptionDict(value="keine", label="Keine (nur im Heimnetz)"),
                        ],
                        mode=sel.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_SMTP_BENUTZER): TEXT,
                vol.Optional(CONF_SMTP_PASSWORT): sel.TextSelector(
                    sel.TextSelectorConfig(type=sel.TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_ABSENDER): EMAIL,
                vol.Optional(CONF_ABSENDER_NAME): TEXT,
                vol.Optional(CONF_ANTWORT_AN): EMAIL,
                vol.Optional(CONF_EMPFAENGER_PLAN): TEXT,
                vol.Optional(CONF_EMPFAENGER_ERINNERUNG): TEXT,
            }
        )
        sugg = {
            k: v
            for k, v in self._opts.items()
            if k in text_keys + [CONF_EMAIL_AKTIV, CONF_SMTP_PORT, CONF_SMTP_VERSCHLUESSELUNG] and v not in (None, "")
        }
        if user_input is not None:
            sugg.update({k: v for k, v in user_input.items() if k != CONF_SMTP_PASSWORT and v not in (None, "")})
        return self.async_show_form(
            step_id="email",
            data_schema=self.add_suggested_values_to_schema(schema, sugg),
            errors=errors,
            description_placeholders={
                "passwort": "gespeichert" if self._opts.get(CONF_SMTP_PASSWORT) else "noch nicht gesetzt"
            },
        )
