"""Konstanten für den Medikamentenplaner."""

from __future__ import annotations

import json
from pathlib import Path

DOMAIN = "medikamentenplaner"
# Version nur in manifest.json pflegen – wird hier beim Laden ausgelesen
VERSION: str = json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8"))["version"]

MAX_SLOTS = 10
STORAGE_VERSION = 1

PLATFORMS = ["sensor", "binary_sensor", "number", "button", "text"]

# Einnahmezeiten (Reihenfolge = Reihenfolge im Tag)
ZEITEN = ["morgens", "mittags", "abends", "nachts"]
ZEIT_LABEL = {
    "morgens": "Morgens",
    "mittags": "Mittags",
    "abends": "Abends",
    "nachts": "Zur Nacht",
}
ZEIT_DEFAULTS = {
    # key: (fällig ab, Erinnerung)
    "morgens": ("05:00:00", "08:00:00"),
    "mittags": ("12:00:00", "13:00:00"),
    "abends": ("18:00:00", "19:00:00"),
    "nachts": ("21:00:00", "22:00:00"),
}

WOCHENTAGE = ["mo", "di", "mi", "do", "fr", "sa", "so"]
WOCHENTAG_LABEL = {
    "mo": "Montag",
    "di": "Dienstag",
    "mi": "Mittwoch",
    "do": "Donnerstag",
    "fr": "Freitag",
    "sa": "Samstag",
    "so": "Sonntag",
}

# Status einer Dosis
ST_GENOMMEN = "genommen"
ST_AUSGELASSEN = "ausgelassen"
ST_OFFEN = "offen"  # fällig, Erinnerungszeit noch nicht erreicht
ST_UEBERFAELLIG = "ueberfaellig"  # Erinnerungszeit vorbei, nicht abgehakt
ST_SPAETER = "spaeter"  # noch nicht fällig
ST_KEINE = "keine"  # heute keine Dosis

# ---- Optionen: Person ----
CONF_PERSON = "person_name"
CONF_GEBURTSDATUM = "geburtsdatum"
CONF_IMPORT = "import_helfer"

# ---- Optionen: Zeiten ----
CONF_TAGESBEGINN = "tagesbeginn"
CONF_AB = "ab"  # Suffix: morgens_ab
CONF_ERINNERUNG = "erinnerung"  # Suffix: morgens_erinnerung

# ---- Optionen: Medikamente ----
CONF_MEDS = "medikamente"  # dict "1".."10" -> med dict
M_NAME = "name"
M_STAERKE = "staerke"
M_HINWEIS = "hinweis"
M_EINHEIT = "einheit"
M_WOCHENTAGE = "wochentage"
M_PACKUNG = "packungsgroesse"
M_WARNSCHWELLE = "warnschwelle"

# ---- Optionen: Benachrichtigung ----
CONF_KANAL_DASHBOARD = "kanal_dashboard"
CONF_NOTIFY_DIENSTE = "notify_dienste"
CONF_NOTIFY_ENTITAETEN = "notify_entitaeten"
CONF_OVERLAY_AKTUALISIEREN = "overlay_aktualisieren"
CONF_KANAL_EMAIL = "kanal_email"
CONF_SAMMELNACHRICHT = "sammelnachricht"
CONF_WIEDERHOLUNG = "wiederholung_minuten"
CONF_MAX_WIEDERHOLUNGEN = "max_wiederholungen"
CONF_NACHBESTELLUNG = "nachbestellung_melden"
CONF_NACHBESTELL_ZEIT = "nachbestell_uhrzeit"

# ---- Optionen: Einnahme-Protokoll ----
CONF_QUELLE_SPEICHERN = "quelle_speichern"
CONF_PROTOKOLL_AUFBEWAHREN = "protokoll_aufbewahren_tage"

# ---- Optionen: E-Mail ----
CONF_EMAIL_AKTIV = "email_aktiv"
CONF_SMTP_SERVER = "smtp_server"
CONF_SMTP_PORT = "smtp_port"
CONF_SMTP_VERSCHLUESSELUNG = "smtp_verschluesselung"
CONF_SMTP_BENUTZER = "smtp_benutzer"
CONF_SMTP_PASSWORT = "smtp_passwort"
CONF_ABSENDER = "absender"
CONF_ABSENDER_NAME = "absender_name"
CONF_ANTWORT_AN = "antwort_an"
CONF_EMPFAENGER_PLAN = "empfaenger_plan"
CONF_EMPFAENGER_ERINNERUNG = "empfaenger_erinnerung"

VERSCHLUESSELUNG = ["starttls", "ssl", "keine"]

DEFAULT_OPTIONS = {
    CONF_TAGESBEGINN: "05:00:00",
    **{f"{z}_{CONF_AB}": v[0] for z, v in ZEIT_DEFAULTS.items()},
    **{f"{z}_{CONF_ERINNERUNG}": v[1] for z, v in ZEIT_DEFAULTS.items()},
    CONF_MEDS: {},
    CONF_KANAL_DASHBOARD: True,
    CONF_NOTIFY_DIENSTE: [],
    CONF_NOTIFY_ENTITAETEN: [],
    CONF_OVERLAY_AKTUALISIEREN: False,
    CONF_KANAL_EMAIL: False,
    CONF_SAMMELNACHRICHT: False,
    CONF_WIEDERHOLUNG: 0,
    CONF_MAX_WIEDERHOLUNGEN: 3,
    CONF_NACHBESTELLUNG: True,
    CONF_NACHBESTELL_ZEIT: "09:00:00",
    CONF_QUELLE_SPEICHERN: True,
    CONF_PROTOKOLL_AUFBEWAHREN: 365,
    CONF_EMAIL_AKTIV: False,
    CONF_SMTP_SERVER: "",
    CONF_SMTP_PORT: 587,
    CONF_SMTP_VERSCHLUESSELUNG: "starttls",
    CONF_SMTP_BENUTZER: "",
    CONF_SMTP_PASSWORT: "",
    CONF_ABSENDER: "",
    CONF_ABSENDER_NAME: "",
    CONF_ANTWORT_AN: "",
    CONF_EMPFAENGER_PLAN: "",
    CONF_EMPFAENGER_ERINNERUNG: "",
}

DEFAULT_MED = {
    M_NAME: "",
    M_STAERKE: "",
    M_HINWEIS: "",
    M_EINHEIT: "Stück",
    **{z: 0.0 for z in ZEITEN},
    M_WOCHENTAGE: list(WOCHENTAGE),
    M_PACKUNG: 0,
    M_WARNSCHWELLE: 14,
}

# "Bestätigt über", wenn nichts angegeben ist
QUELLE_DASHBOARD = "Dashboard"  # Karte ohne eigenen Namen oder Dienst eines Benutzers
QUELLE_APP = "App"  # Knopf in der Push-Nachricht
QUELLE_TASTE = "Taste"  # Button-Entität
QUELLE_AUTOMATION = "Automation"  # Dienst ohne Benutzer
MAX_QUELLE = 40

EVENT_REMINDER = f"{DOMAIN}_erinnerung"
EVENT_DOSE = f"{DOMAIN}_einnahme"
ACTION_PREFIX = "MEDMGR"

FRONTEND_URL = f"/{DOMAIN}_static"
CARD_FILE = "medikamentenplaner-card.js"
