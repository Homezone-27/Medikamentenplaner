"""Laufzeit-Logik einer Person (ein Konfigurationseintrag = eine Person)."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logic
from .const import (
    ACTION_PREFIX,
    CONF_EMAIL_AKTIV,
    CONF_EMPFAENGER_ERINNERUNG,
    CONF_EMPFAENGER_PLAN,
    CONF_GEBURTSDATUM,
    CONF_KANAL_DASHBOARD,
    CONF_KANAL_EMAIL,
    CONF_MAX_WIEDERHOLUNGEN,
    CONF_NACHBESTELL_ZEIT,
    CONF_NACHBESTELLUNG,
    CONF_NOTIFY_DIENSTE,
    CONF_NOTIFY_ENTITAETEN,
    CONF_OVERLAY_AKTUALISIEREN,
    CONF_PERSON,
    CONF_PROTOKOLL_AUFBEWAHREN,
    CONF_QUELLE_SPEICHERN,
    CONF_SAMMELNACHRICHT,
    CONF_WIEDERHOLUNG,
    DEFAULT_OPTIONS,
    DOMAIN,
    EVENT_DOSE,
    EVENT_REMINDER,
    M_EINHEIT,
    M_HINWEIS,
    M_NAME,
    M_PACKUNG,
    M_STAERKE,
    MAX_QUELLE,
    ST_AUSGELASSEN,
    ST_GENOMMEN,
    STORAGE_VERSION,
    WOCHENTAGE,
    ZEIT_LABEL,
    ZEITEN,
)
from .mailer import (
    MailError,
    plan_html,
    plan_pdf,
    plan_text,
    protokoll_pdf,
    send_mail,
)

_LOGGER = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_VERLAUF = 20000  # Obergrenze zusätzlich zur eingestellten Aufbewahrung


def valid_email(value: str | None) -> bool:
    return bool(value and EMAIL_RE.match(value.strip()))


class MedicationManager:
    """Hält Zustand, Zeitsteuerung und Benachrichtigungen einer Person."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._data: dict[str, Any] = {}
        self._listeners: set[Callable[[], None]] = set()
        self._unsubs: list[CALLBACK_TYPE] = []
        self._repeat_unsubs: dict[str, CALLBACK_TYPE] = {}
        self._protokoll_cache: tuple[str, list[dict[str, Any]]] | None = None

    # ------------------------------------------------------------------ Basis

    @property
    def opts(self) -> dict[str, Any]:
        return {**DEFAULT_OPTIONS, **self.entry.data, **self.entry.options}

    @property
    def person(self) -> str:
        return str(self.opts.get(CONF_PERSON) or self.entry.title)

    @property
    def meds(self) -> dict[int, dict[str, Any]]:
        return logic.active_meds(self.opts)

    @property
    def entry_id(self) -> str:
        return self.entry.entry_id

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        self._data = stored or {}
        if stored is None and self.entry.data.get("import_bestand"):
            # Erststart nach Übernahme aus den alten Helfern
            self._data["bestand"] = {
                k: float(v) for k, v in self.entry.data["import_bestand"].items()
            }
            await self._store.async_save(self._data)
        self._data.setdefault("bestand", {})
        self._data.setdefault("tag", "")
        self._data.setdefault("eintraege", {})
        self._data.setdefault("verlauf", [])
        self._data.setdefault("plan_empfaenger", "")
        # Bestand aus dem Optionsdialog genau einmal übernehmen
        upd = self.entry.options.get("bestand_update") or {}
        if upd.get("id") and upd.get("id") != self._data.get("bestand_update_id"):
            for key, value in (upd.get("werte") or {}).items():
                self._data["bestand"][str(key)] = max(float(value), 0.0)
            self._data["bestand_update_id"] = upd["id"]
            await self._store.async_save(self._data)
        # Bestände entfernter Plätze aufräumen
        aktiv = {str(s) for s in self.meds}
        for key in list(self._data["bestand"]):
            if key not in aktiv:
                self._data["bestand"].pop(key)

    async def async_save(self) -> None:
        await self._store.async_save(self._data)

    async def async_remove_store(self) -> None:
        await self._store.async_remove()

    @callback
    def async_add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(cb)

        @callback
        def remove() -> None:
            self._listeners.discard(cb)

        return remove

    @callback
    def _update(self) -> None:
        for cb in list(self._listeners):
            cb()

    # ------------------------------------------------------------------ Zeitsteuerung

    @callback
    def async_start(self) -> None:
        opts = self.opts
        start = logic.day_start_min(opts)
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_new_day, hour=start // 60, minute=start % 60, second=0
            )
        )
        for zeit in ZEITEN:
            if not any(logic.dose(m, zeit) > 0 for m in self.meds.values()):
                continue
            _, er_min = logic.zeit_times(opts, zeit)
            self._unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._make_reminder_cb(zeit),
                    hour=er_min // 60,
                    minute=er_min % 60,
                    second=0,
                )
            )
        if opts.get(CONF_NACHBESTELLUNG):
            nb = logic.parse_time(opts.get(CONF_NACHBESTELL_ZEIT), "09:00:00")
            self._unsubs.append(
                async_track_time_change(
                    self.hass, self._on_stock_check, hour=nb // 60, minute=nb % 60, second=0
                )
            )
        # Jede Minute: Status (fällig/überfällig) neu berechnen
        self._unsubs.append(
            async_track_time_change(self.hass, self._on_tick, second=5)
        )

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for unsub in self._repeat_unsubs.values():
            unsub()
        self._repeat_unsubs.clear()

    def _bg(self, coro: Any, name: str) -> None:
        self.entry.async_create_background_task(self.hass, coro, f"{DOMAIN}_{name}")

    @callback
    def _on_tick(self, _now: datetime) -> None:
        self._update()

    @callback
    def _on_new_day(self, _now: datetime) -> None:
        self._data["tag"] = logic.day_id(dt_util.now(), self.opts)
        self._data["eintraege"] = {}
        for unsub in self._repeat_unsubs.values():
            unsub()
        self._repeat_unsubs.clear()
        self._bg(self.async_save(), "save")
        self._bg(self._refresh_dashboard_and_overlay(), "neuer_tag")
        self._update()

    def _make_reminder_cb(self, zeit: str) -> Callable[[datetime], None]:
        @callback
        def _cb(_now: datetime) -> None:
            self._bg(self.async_remind(zeit, 0), f"erinnerung_{zeit}")

        return _cb

    @callback
    def _on_stock_check(self, _now: datetime) -> None:
        self._bg(self.async_stock_check(), "nachbestellung")

    # ------------------------------------------------------------------ Zustand

    def now(self) -> datetime:
        return dt_util.now()

    def entries(self, now: datetime | None = None) -> dict[str, str]:
        now = now or self.now()
        if self._data.get("tag") != logic.day_id(now, self.opts):
            return {}
        return self._data.get("eintraege", {})

    def status(self, slot: int, zeit: str, now: datetime | None = None) -> str:
        now = now or self.now()
        med = self.meds.get(slot)
        if med is None:
            return "keine"
        return logic.dose_status(med, zeit, now, self.opts, self.entries(now), slot)

    def bestand(self, slot: int) -> float:
        try:
            return float(self._data["bestand"].get(str(slot), 0))
        except (TypeError, ValueError):
            return 0.0

    def reichweite(self, slot: int) -> int | None:
        med = self.meds.get(slot)
        return logic.reichweite(med, self.bestand(slot)) if med else None

    def leer_am(self, slot: int) -> str | None:
        tage = self.reichweite(slot)
        if tage is None:
            return None
        return (dt_util.now().date() + timedelta(days=tage)).isoformat()

    def warnung(self, slot: int) -> bool:
        med = self.meds.get(slot)
        tage = self.reichweite(slot)
        schwelle = logic.warnschwelle(med) if med else 0
        return tage is not None and schwelle > 0 and tage < schwelle

    def letzte_einnahme(self, slot: int) -> dict[str, Any] | None:
        for item in reversed(self._data.get("verlauf", [])):
            if item.get("platz") == slot:
                return item
        return None

    @property
    def plan_empfaenger(self) -> str:
        return str(self._data.get("plan_empfaenger") or "")

    async def async_set_plan_empfaenger(self, value: str) -> None:
        self._data["plan_empfaenger"] = value.strip()
        await self.async_save()
        self._update()

    # ------------------------------------------------------------------ Aktionen

    def _require_slot(self, slot: int) -> dict[str, Any]:
        med = self.meds.get(int(slot))
        if med is None:
            raise ServiceValidationError(
                f"Platz {slot} ist bei {self.person} nicht belegt."
            )
        return med

    async def _herkunft(self, quelle: str, user_id: str | None) -> dict[str, str]:
        """Felder "Bestätigt über" und "Bestätigt von" für das Protokoll."""
        if not self.opts.get(CONF_QUELLE_SPEICHERN):
            return {}
        out = {"quelle": " ".join(str(quelle or "").split())[:MAX_QUELLE]}
        user = await self.hass.auth.async_get_user(user_id) if user_id else None
        if user and user.name:
            out["benutzer"] = user.name
        return out

    async def async_take(
        self,
        slot: int,
        zeit: str | None = None,
        modus: str = ST_GENOMMEN,
        quelle: str = "",
        user_id: str | None = None,
    ) -> bool:
        """Dosis abhaken. Ohne Zeit: älteste offene, fällige Dosis."""
        herkunft = await self._herkunft(quelle, user_id)
        med = self._require_slot(slot)
        now = self.now()
        entries = self.entries(now)
        if not zeit or zeit == "auto":
            zeit = logic.auto_zeit(med, now, self.opts, entries, slot)
            if zeit is None:
                return False
        elif zeit not in ZEITEN:
            raise ServiceValidationError(f"Unbekannte Einnahmezeit: {zeit}")
        elif logic.dose_status(med, zeit, now, self.opts, entries, slot) in (
            ST_GENOMMEN,
            ST_AUSGELASSEN,
            "keine",
        ):
            return False
        dosis = logic.dose(med, zeit)
        if dosis <= 0:
            return False
        if self._data.get("tag") != logic.day_id(now, self.opts):
            self._data["tag"] = logic.day_id(now, self.opts)
            self._data["eintraege"] = {}
        if modus == ST_GENOMMEN:
            self._data["bestand"][str(slot)] = max(self.bestand(slot) - dosis, 0.0)
        self._data["eintraege"][f"{slot}_{zeit}"] = modus
        self._data["verlauf"].append(
            {
                "zeitpunkt": now.isoformat(timespec="seconds"),
                "platz": slot,
                "name": med[M_NAME],
                "einnahme": zeit,
                "dosis": dosis,
                "einheit": med.get(M_EINHEIT) or "Stück",
                "aktion": modus,
                **herkunft,
            }
        )
        self._verlauf_kuerzen(now)
        await self.async_save()
        self.hass.bus.async_fire(
            EVENT_DOSE,
            {
                "config_entry_id": self.entry_id,
                "person": self.person,
                "platz": slot,
                "medikament": med[M_NAME],
                "einnahme": zeit,
                "dosis": dosis,
                "aktion": modus,
                "bestand": self.bestand(slot),
                **herkunft,
            },
        )
        self._update()
        await self._after_dose(slot, zeit)
        return True

    async def async_take_all(
        self,
        zeit: str | None,
        modus: str = ST_GENOMMEN,
        quelle: str = "",
        user_id: str | None = None,
    ) -> int:
        now = self.now()
        items = logic.open_items(now, self.opts, self.entries(now), zeit_filter=zeit)
        count = 0
        for slot, z, _ in items:
            if await self.async_take(slot, z, modus, quelle, user_id):
                count += 1
        return count

    async def async_reset_dose(self, slot: int, zeit: str) -> bool:
        """Abhaken rückgängig machen (Bestand wird bei 'genommen' zurückgebucht)."""
        med = self._require_slot(slot)
        entries = self.entries()
        key = f"{slot}_{zeit}"
        state = entries.get(key)
        if state is None:
            return False
        if state == ST_GENOMMEN:
            self._data["bestand"][str(slot)] = self.bestand(slot) + logic.dose(med, zeit)
        entries.pop(key, None)
        self._data["verlauf"].append(
            {
                "zeitpunkt": self.now().isoformat(timespec="seconds"),
                "platz": slot,
                "name": med[M_NAME],
                "einnahme": zeit,
                "aktion": "rueckgaengig",
            }
        )
        await self.async_save()
        self._update()
        await self._refresh_dashboard_and_overlay()
        return True

    async def async_set_stock(self, slot: int, value: float) -> None:
        self._require_slot(slot)
        self._data["bestand"][str(slot)] = max(float(value), 0.0)
        await self.async_save()
        self._update()

    async def async_preset_stock(self, values: dict[int, float]) -> None:
        """Bestand aus dem Optionsdialog setzen (auch für neu angelegte Plätze)."""
        for slot, value in values.items():
            self._data["bestand"][str(slot)] = max(float(value), 0.0)
        await self.async_save()

    async def async_add_stock(self, slot: int, amount: float | None = None) -> None:
        med = self._require_slot(slot)
        if amount is None:
            amount = float(med.get(M_PACKUNG) or 0)
            if amount <= 0:
                raise ServiceValidationError(
                    f"Für {med[M_NAME]} ist keine Packungsgröße hinterlegt."
                )
        await self.async_set_stock(slot, self.bestand(slot) + float(amount))

    # ------------------------------------------------------------------ Einnahme-Protokoll

    def _verlauf_kuerzen(self, now: datetime) -> None:
        tage = max(int(self.opts.get(CONF_PROTOKOLL_AUFBEWAHREN) or 365), 1)
        grenze = now - timedelta(days=tage + 1)

        def behalten(item: dict[str, Any]) -> bool:
            zeitpunkt = dt_util.parse_datetime(str(item.get("zeitpunkt") or ""))
            return zeitpunkt is not None and zeitpunkt >= grenze

        self._data["verlauf"] = [i for i in self._data["verlauf"] if behalten(i)][-MAX_VERLAUF:]

    def verlauf_stand(self) -> str:
        """Ändert sich mit jeder Bestätigung – die Karte lädt die Tabelle dann neu."""
        verlauf = self._data.get("verlauf") or []
        if not verlauf:
            return "0"
        return f"{len(verlauf)}_{verlauf[-1].get('zeitpunkt')}_{verlauf[-1].get('platz')}"

    def _protokoll(self) -> list[dict[str, Any]]:
        stand = self.verlauf_stand()
        if self._protokoll_cache is None or self._protokoll_cache[0] != stand:
            self._protokoll_cache = (stand, logic.protokoll(self._data.get("verlauf") or [], self.opts))
        return self._protokoll_cache[1]

    def letzte_bestaetigung(self) -> str | None:
        eintraege = self._protokoll()
        return eintraege[-1]["zeitpunkt"] if eintraege else None

    def protokoll(self, tage: int) -> dict[str, Any]:
        """Einnahmen der letzten Tage (heute eingeschlossen), neueste zuerst."""
        ab = (logic.day_date(self.now(), self.opts) - timedelta(days=max(int(tage), 1) - 1)).isoformat()
        einnahmen = [e for e in self._protokoll() if e["tag"] >= ab]
        gruppen = logic.protokoll_gruppen(einnahmen)
        for g in gruppen:
            g["einnahme_label"] = ZEIT_LABEL.get(g["einnahme"], g["einnahme"])
        return {
            "person": self.person,
            "ab": ab,
            "einnahmen": [dict(e) for e in reversed(einnahmen)],
            "gruppen": gruppen[::-1],
        }

    # ------------------------------------------------------------------ Benachrichtigungen

    def _tag(self, slot: int | str, zeit: str) -> str:
        return f"medmgr_{self.entry_id}_{slot}_{zeit}"

    def _action(self, slot: int | str, zeit: str, what: str) -> str:
        return f"{ACTION_PREFIX}_{self.entry_id}_{slot}_{zeit}_{what}"

    def _mobile_services(self) -> list[str]:
        return [s for s in self.opts.get(CONF_NOTIFY_DIENSTE) or [] if s.startswith("mobile_app_")]

    def _overdue_text(self) -> str:
        now = self.now()
        items = logic.open_items(now, self.opts, self.entries(now), only_overdue=True)
        if not items:
            return ""
        return " · ".join(f"{m[M_NAME]} ({ZEIT_LABEL[z].lower()})" for _, z, m in items) + " noch nicht genommen"

    async def _notify_service(self, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call("notify", service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - Benachrichtigung darf nie die Logik stoppen
            _LOGGER.warning("Benachrichtigung über notify.%s fehlgeschlagen: %s", service, err)

    async def _notify_entities(self, message: str) -> None:
        targets = self.opts.get(CONF_NOTIFY_ENTITAETEN) or []
        if not targets:
            return
        try:
            await self.hass.services.async_call(
                "notify",
                "send_message",
                {"message": message},
                target={"entity_id": targets},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("notify.send_message an %s fehlgeschlagen: %s", targets, err)

    async def _send_email_safe(self, to: list[str], subject: str, text: str, html: str | None = None) -> None:
        try:
            await self.hass.async_add_executor_job(send_mail, self.opts, to, subject, text, html, None)
        except MailError as err:
            _LOGGER.warning("E-Mail an %s fehlgeschlagen: %s", to, err)

    def _reminder_recipients(self) -> list[str]:
        opts = self.opts
        addr = str(opts.get(CONF_EMPFAENGER_ERINNERUNG) or opts.get(CONF_EMPFAENGER_PLAN) or "")
        return [a.strip() for a in addr.replace(";", ",").split(",") if valid_email(a)]

    async def async_remind(self, zeit: str, repeat: int) -> None:
        """Erinnerung für eine Einnahmezeit (und Wiederholungen)."""
        self._repeat_unsubs.pop(zeit, None)
        opts = self.opts
        now = self.now()
        items = logic.open_items(now, opts, self.entries(now), zeit_filter=zeit)
        if not items:
            return
        label = ZEIT_LABEL[zeit]
        title = f"Medikamente {self.person}"
        self.hass.bus.async_fire(
            EVENT_REMINDER,
            {
                "config_entry_id": self.entry_id,
                "person": self.person,
                "einnahme": zeit,
                "wiederholung": repeat,
                "medikamente": [
                    {"platz": s, "name": m[M_NAME], "dosis": logic.dose(m, zeit)} for s, _, m in items
                ],
            },
        )

        # App / andere notify-Dienste
        dienste = opts.get(CONF_NOTIFY_DIENSTE) or []
        for service in dienste:
            mobile = service.startswith("mobile_app_")
            if opts.get(CONF_SAMMELNACHRICHT) or not mobile:
                lines = [
                    f"{m[M_NAME]}: {logic.fmt_dose(logic.dose(m, zeit))} {m.get(M_EINHEIT) or ''}".strip()
                    for _, _, m in items
                ]
                data: dict[str, Any] = {
                    "title": title,
                    "message": f"{label} noch offen: " + ", ".join(lines),
                }
                if mobile:
                    data["data"] = {
                        "tag": self._tag(0, zeit),
                        "actions": [
                            {"action": self._action(0, zeit, "TAKEALL"), "title": "Alle genommen"},
                            {"action": self._action(0, zeit, "SKIPALL"), "title": "Ausgelassen"},
                        ],
                    }
                await self._notify_service(service, data)
                continue
            for slot, _, med in items:
                d = logic.dose(med, zeit)
                await self._notify_service(
                    service,
                    {
                        "title": title,
                        "message": f"{med[M_NAME]} ({label.lower()}, {logic.fmt_dose(d)} {med.get(M_EINHEIT) or 'Stück'}) noch nicht genommen.",
                        "data": {
                            "tag": self._tag(slot, zeit),
                            "actions": [
                                {"action": self._action(slot, zeit, "TAKE"), "title": "Genommen"},
                                {"action": self._action(slot, zeit, "SKIP"), "title": "Ausgelassen"},
                            ],
                        },
                    },
                )

        # notify-Entitäten (z. B. Tablet-Overlay)
        if opts.get(CONF_NOTIFY_ENTITAETEN):
            msg = self._overdue_text() or (
                f"{self.person}: " + ", ".join(m[M_NAME] for _, _, m in items) + f" ({label.lower()}) noch nicht genommen"
            )
            await self._notify_entities(msg)

        # Dashboard
        await self._refresh_dashboard()

        # E-Mail (nur bei der ersten Erinnerung, keine Mail-Flut)
        if repeat == 0 and opts.get(CONF_KANAL_EMAIL) and opts.get(CONF_EMAIL_AKTIV):
            to = self._reminder_recipients()
            if to:
                text = f"Hallo {self.person},\n\nfolgende Medikamente ({label.lower()}) sind noch nicht abgehakt:\n\n"
                text += "\n".join(
                    f"- {m[M_NAME]}: {logic.fmt_dose(logic.dose(m, zeit))} {m.get(M_EINHEIT) or 'Stück'}"
                    + (f" ({m.get(M_HINWEIS)})" if m.get(M_HINWEIS) else "")
                    for _, _, m in items
                )
                text += "\n\nDiese Nachricht wurde von Home Assistant gesendet."
                await self._send_email_safe(to, f"Erinnerung: Medikamente {label.lower()}", text)

        # Wiederholung planen
        minutes = int(opts.get(CONF_WIEDERHOLUNG) or 0)
        if minutes > 0 and repeat < int(opts.get(CONF_MAX_WIEDERHOLUNGEN) or 0):

            @callback
            def _again(_now: datetime) -> None:
                self._bg(self.async_remind(zeit, repeat + 1), f"wiederholung_{zeit}")

            self._repeat_unsubs[zeit] = async_call_later(self.hass, minutes * 60, _again)

    async def _after_dose(self, slot: int, zeit: str) -> None:
        """Nach dem Abhaken: Push entfernen, Dashboard/Overlay aktualisieren."""
        now = self.now()
        rest = logic.open_items(now, self.opts, self.entries(now), zeit_filter=zeit)
        for service in self._mobile_services():
            await self._notify_service(
                service, {"message": "clear_notification", "data": {"tag": self._tag(slot, zeit)}}
            )
            if not rest:
                await self._notify_service(
                    service, {"message": "clear_notification", "data": {"tag": self._tag(0, zeit)}}
                )
        if not rest and zeit in self._repeat_unsubs:
            self._repeat_unsubs.pop(zeit)()
        await self._refresh_dashboard_and_overlay()

    async def _refresh_dashboard(self) -> None:
        if not self.opts.get(CONF_KANAL_DASHBOARD):
            return
        nid = f"{DOMAIN}_{self.entry_id}"
        text = self._overdue_text()
        if text:
            persistent_notification.async_create(
                self.hass, text + ".", title=f"Medikamente {self.person}", notification_id=nid
            )
        else:
            persistent_notification.async_dismiss(self.hass, nid)

    async def _refresh_dashboard_and_overlay(self) -> None:
        await self._refresh_dashboard()
        if self.opts.get(CONF_OVERLAY_AKTUALISIEREN) and self.opts.get(CONF_NOTIFY_ENTITAETEN):
            await self._notify_entities(self._overdue_text())

    async def async_stock_check(self, force: bool = False) -> list[str]:
        """Nachbestell-Warnung über die gewählten Kanäle."""
        opts = self.opts
        lines = []
        for slot, med in self.meds.items():
            if self.warnung(slot):
                lines.append(
                    f"{med[M_NAME]}: Bestand {logic.fmt_num(self.bestand(slot))}, reicht noch {self.reichweite(slot)} Tage"
                )
        if not lines:
            persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{self.entry_id}_bestand")
            return []
        if not (opts.get(CONF_NACHBESTELLUNG) or force):
            return lines
        title = f"Nachbestellen – {self.person}"
        msg = "\n".join(lines)
        for service in opts.get(CONF_NOTIFY_DIENSTE) or []:
            await self._notify_service(service, {"title": title, "message": msg})
        if opts.get(CONF_NOTIFY_ENTITAETEN) and not opts.get(CONF_OVERLAY_AKTUALISIEREN):
            await self._notify_entities(f"{title}: " + "; ".join(lines))
        if opts.get(CONF_KANAL_DASHBOARD):
            persistent_notification.async_create(
                self.hass, msg, title=title, notification_id=f"{DOMAIN}_{self.entry_id}_bestand"
            )
        if opts.get(CONF_KANAL_EMAIL) and opts.get(CONF_EMAIL_AKTIV):
            to = self._reminder_recipients()
            if to:
                await self._send_email_safe(
                    to,
                    title,
                    f"Hallo {self.person},\n\nfolgende Medikamente gehen bald zur Neige:\n\n- "
                    + "\n- ".join(lines)
                    + "\n\nDiese Nachricht wurde von Home Assistant gesendet.",
                )
        return lines

    # ------------------------------------------------------------------ Plan per E-Mail

    def plan_recipient(self, override: str | None = None) -> str:
        for cand in (override, self.plan_empfaenger, self.opts.get(CONF_EMPFAENGER_PLAN)):
            if cand and str(cand).strip():
                return str(cand).strip()
        return ""

    def _geburtsdatum(self) -> str:
        raw = str(self.opts.get(CONF_GEBURTSDATUM) or "").strip()
        try:
            return datetime.strptime(raw, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return raw

    def plan_pdf_bytes(self) -> bytes:
        return plan_pdf(self.person, self._geburtsdatum(), dt_util.now().strftime("%d.%m.%Y"), self.meds)

    async def async_send_plan(self, empfaenger: str | None = None, protokoll_tage: int = 0) -> str:
        opts = self.opts
        if not opts.get(CONF_EMAIL_AKTIV):
            raise ServiceValidationError(
                f"Für {self.person} ist kein E-Mail-Versand eingerichtet (Optionen → E-Mail)."
            )
        addr = self.plan_recipient(empfaenger)
        to = [a.strip() for a in addr.replace(";", ",").split(",") if a.strip()]
        if not to or not all(valid_email(a) for a in to):
            raise ServiceValidationError(f"Ungültige E-Mail-Adresse: \"{addr}\"")
        stand = dt_util.now().strftime("%d.%m.%Y")
        geb = self._geburtsdatum()
        meds = self.meds
        pdf = await self.hass.async_add_executor_job(plan_pdf, self.person, geb, stand, meds)
        datei = f"{re.sub(r'[^A-Za-z0-9]+', '_', self.person).strip('_')}_{dt_util.now():%Y-%m-%d}.pdf"
        anhaenge = [(f"Medikationsplan_{datei}", pdf, "application/pdf")]
        if protokoll_tage > 0:
            daten = self.protokoll(protokoll_tage)
            prot = await self.hass.async_add_executor_job(
                protokoll_pdf,
                self.person,
                geb,
                f"{dt_util.parse_date(daten['ab']):%d.%m.%Y} bis {stand}",
                daten["gruppen"],
                bool(opts.get(CONF_QUELLE_SPEICHERN)),
            )
            anhaenge.append((f"Einnahmen_{datei}", prot, "application/pdf"))
        try:
            await self.hass.async_add_executor_job(
                send_mail,
                opts,
                to,
                f"Medikationsplan {self.person} (Stand {stand})",
                plan_text(self.person, geb, stand, meds),
                plan_html(self.person, geb, stand, meds),
                anhaenge,
            )
        except MailError as err:
            raise HomeAssistantError(f"Medikationsplan konnte nicht gesendet werden: {err}") from err
        return ", ".join(to)

    # ------------------------------------------------------------------ Übersicht für Karte/Sensor

    def bestand_entity_id(self, slot: int) -> str | None:
        reg = er.async_get(self.hass)
        return reg.async_get_entity_id("number", DOMAIN, f"{self.entry_id}_{slot}_bestand")

    def overview(self) -> dict[str, Any]:
        opts = self.opts
        now = self.now()
        entries = self.entries(now)
        meds_out = []
        for slot, med in self.meds.items():
            tage = med.get("wochentage") or WOCHENTAGE
            meds_out.append(
                {
                    "platz": slot,
                    "name": med[M_NAME],
                    "staerke": med.get(M_STAERKE) or "",
                    "hinweis": med.get(M_HINWEIS) or "",
                    "einheit": med.get(M_EINHEIT) or "Stück",
                    "dosen": {z: logic.dose(med, z) for z in ZEITEN},
                    "dosen_text": {z: logic.fmt_dose(logic.dose(med, z)) for z in ZEITEN},
                    "status": {
                        z: logic.dose_status(med, z, now, opts, entries, slot) for z in ZEITEN
                    },
                    "tage": "täglich" if len(tage) == 7 else ", ".join(t.capitalize() for t in WOCHENTAGE if t in tage),
                    "bestand": self.bestand(slot),
                    "pro_tag": round(logic.daily_avg(med), 2),
                    "reichweite": self.reichweite(slot),
                    "leer_am": self.leer_am(slot),
                    "warnung": self.warnung(slot),
                    "warnschwelle": logic.warnschwelle(med),
                    "packungsgroesse": float(med.get(M_PACKUNG) or 0),
                    "bestand_entity": self.bestand_entity_id(slot),
                }
            )
        zeiten = []
        for z in ZEITEN:
            ab, er_min = logic.zeit_times(opts, z)
            zeiten.append(
                {
                    "key": z,
                    "label": ZEIT_LABEL[z],
                    "ab": logic.fmt_time(ab),
                    "erinnerung": logic.fmt_time(er_min),
                    "aktiv": any(logic.dose(m, z) > 0 for m in self.meds.values()),
                }
            )
        offen = logic.open_items(now, opts, entries)
        nxt = logic.next_dose(now, opts, entries)
        return {
            "medmgr_entry_id": self.entry_id,
            "medmgr_typ": "uebersicht",
            "person": self.person,
            "tag": logic.day_id(now, opts),
            "zeiten": zeiten,
            "medikamente": meds_out,
            "offen": [f"{m[M_NAME]} ({ZEIT_LABEL[z].lower()})" for _, z, m in offen],
            "ueberfaellig": [
                f"{m[M_NAME]} ({ZEIT_LABEL[z].lower()})"
                for s, z, m in offen
                if logic.dose_status(m, z, now, opts, entries, s) == "ueberfaellig"
            ],
            "naechste_einnahme": nxt[0].isoformat() if nxt else None,
            "naechste_medikamente": nxt[1] if nxt else [],
            "email_aktiv": bool(opts.get(CONF_EMAIL_AKTIV)),
            "plan_empfaenger": self.plan_recipient(),
            "letzte_bestaetigung": self.letzte_bestaetigung(),
            "verlauf_stand": self.verlauf_stand(),
        }
