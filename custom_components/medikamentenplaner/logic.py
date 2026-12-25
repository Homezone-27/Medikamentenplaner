"""Reine Berechnungslogik (ohne Home-Assistant-Abhängigkeiten, gut testbar)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .const import (
    CONF_AB,
    CONF_ERINNERUNG,
    CONF_MEDS,
    CONF_TAGESBEGINN,
    M_NAME,
    M_WARNSCHWELLE,
    M_WOCHENTAGE,
    ST_AUSGELASSEN,
    ST_GENOMMEN,
    ST_KEINE,
    ST_OFFEN,
    ST_SPAETER,
    ST_UEBERFAELLIG,
    WOCHENTAGE,
    ZEITEN,
)

_FRAC = {0.25: "¼", 0.5: "½", 0.75: "¾"}


def parse_time(value: str | None, fallback: str = "00:00:00") -> int:
    """'HH:MM[:SS]' -> Minuten seit Mitternacht."""
    try:
        parts = str(value or fallback).split(":")
        return (int(parts[0]) % 24) * 60 + int(parts[1]) % 60
    except (ValueError, IndexError):
        parts = fallback.split(":")
        return int(parts[0]) * 60 + int(parts[1])


def fmt_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def fmt_dose(value: float) -> str:
    """1.5 -> '1½', 0.25 -> '¼', 2 -> '2'."""
    value = round(float(value or 0) * 4) / 4
    whole = int(value)
    frac = round(value - whole, 2)
    if frac in _FRAC:
        return (str(whole) if whole else "") + _FRAC[frac]
    return str(whole)


def fmt_num(value: float) -> str:
    """Zahl ohne unnötige Nachkommastellen, deutsches Komma."""
    return f"{float(value or 0):g}".replace(".", ",")


def minutes_of(now: datetime) -> int:
    return now.hour * 60 + now.minute


def day_start_min(opts: dict[str, Any]) -> int:
    return parse_time(opts.get(CONF_TAGESBEGINN), "05:00:00")


def offset(minutes: int, start: int) -> int:
    """Minuten seit Tagesbeginn (Tag läuft von start bis start am Folgetag)."""
    return (minutes - start) % 1440


def day_date(now: datetime, opts: dict[str, Any]) -> date:
    """Datum des laufenden 'Medikamenten-Tags' (vor Tagesbeginn = Vortag)."""
    if minutes_of(now) < day_start_min(opts):
        return (now - timedelta(days=1)).date()
    return now.date()


def day_id(now: datetime, opts: dict[str, Any]) -> str:
    return day_date(now, opts).isoformat()


def zeit_times(opts: dict[str, Any], zeit: str) -> tuple[int, int]:
    """(fällig ab, Erinnerung) einer Einnahmezeit in Minuten."""
    from .const import ZEIT_DEFAULTS

    ab_def, er_def = ZEIT_DEFAULTS[zeit]
    ab = parse_time(opts.get(f"{zeit}_{CONF_AB}"), ab_def)
    er = parse_time(opts.get(f"{zeit}_{CONF_ERINNERUNG}"), er_def)
    return ab, er


def active_meds(opts: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Belegte Plätze, sortiert."""
    meds = opts.get(CONF_MEDS) or {}
    out: dict[int, dict[str, Any]] = {}
    for key, med in meds.items():
        if str(med.get(M_NAME) or "").strip():
            out[int(key)] = med
    return dict(sorted(out.items()))


def takes_on_day(med: dict[str, Any], day: date) -> bool:
    tage = med.get(M_WOCHENTAGE) or WOCHENTAGE
    return WOCHENTAGE[day.weekday()] in tage


def dose(med: dict[str, Any], zeit: str) -> float:
    try:
        return max(float(med.get(zeit) or 0), 0.0)
    except (TypeError, ValueError):
        return 0.0


def dose_status(
    med: dict[str, Any],
    zeit: str,
    now: datetime,
    opts: dict[str, Any],
    entries: dict[str, str],
    slot: int,
) -> str:
    """Status einer Dosis im laufenden Tag."""
    if dose(med, zeit) <= 0 or not takes_on_day(med, day_date(now, opts)):
        return ST_KEINE
    done = entries.get(f"{slot}_{zeit}")
    if done in (ST_GENOMMEN, ST_AUSGELASSEN):
        return done
    start = day_start_min(opts)
    ab, er = zeit_times(opts, zeit)
    cur = offset(minutes_of(now), start)
    if cur < offset(ab, start):
        return ST_SPAETER
    # Erinnerung vor "fällig ab" eingestellt -> wie "fällig ab" behandeln
    if cur >= max(offset(er, start), offset(ab, start)):
        return ST_UEBERFAELLIG
    return ST_OFFEN


def auto_zeit(
    med: dict[str, Any],
    now: datetime,
    opts: dict[str, Any],
    entries: dict[str, str],
    slot: int,
) -> str | None:
    """Älteste offene, bereits fällige Dosis eines Platzes."""
    for zeit in ZEITEN:
        if dose_status(med, zeit, now, opts, entries, slot) in (
            ST_OFFEN,
            ST_UEBERFAELLIG,
        ):
            return zeit
    return None


def daily_avg(med: dict[str, Any]) -> float:
    """Durchschnittliche Tagesmenge (berücksichtigt Wochentage)."""
    tage = med.get(M_WOCHENTAGE) or WOCHENTAGE
    return sum(dose(med, z) for z in ZEITEN) * len(tage) / 7


def reichweite(med: dict[str, Any], bestand: float) -> int | None:
    avg = daily_avg(med)
    if avg <= 0:
        return None
    return int(max(bestand, 0) // avg)


def warnschwelle(med: dict[str, Any]) -> int:
    try:
        return int(med.get(M_WARNSCHWELLE) or 0)
    except (TypeError, ValueError):
        return 0


def next_dose(
    now: datetime,
    opts: dict[str, Any],
    entries: dict[str, str],
) -> tuple[datetime, list[str]] | None:
    """Nächste noch nicht fällige Einnahme (Zeitpunkt 'fällig ab', Medikamente)."""
    meds = active_meds(opts)
    start = day_start_min(opts)
    cur = offset(minutes_of(now), start)
    best: tuple[int, list[str]] | None = None
    for zeit in ZEITEN:
        ab, _ = zeit_times(opts, zeit)
        names = [
            m[M_NAME]
            for s, m in meds.items()
            if dose_status(m, zeit, now, opts, entries, s) == ST_SPAETER
        ]
        if not names:
            continue
        off = offset(ab, start)
        if off > cur and (best is None or off < best[0]):
            best = (off, names)
    if best is None:
        return None
    delta = best[0] - cur
    target = (now + timedelta(minutes=delta)).replace(second=0, microsecond=0)
    return target, best[1]


def open_items(
    now: datetime,
    opts: dict[str, Any],
    entries: dict[str, str],
    only_overdue: bool = False,
    zeit_filter: str | None = None,
) -> list[tuple[int, str, dict[str, Any]]]:
    """Offene Dosen als (Platz, Zeit, Medikament)."""
    want = (ST_UEBERFAELLIG,) if only_overdue else (ST_OFFEN, ST_UEBERFAELLIG)
    out = []
    for zeit in ZEITEN:
        if zeit_filter and zeit != zeit_filter:
            continue
        for slot, med in active_meds(opts).items():
            if dose_status(med, zeit, now, opts, entries, slot) in want:
                out.append((slot, zeit, med))
    return out


# --------------------------------------------------------------------------- Einnahme-Protokoll


def protokoll(verlauf: list[dict[str, Any]], opts: dict[str, Any]) -> list[dict[str, Any]]:
    """Gültige Einnahmen, älteste zuerst. Rückgängig gemachte Haken fallen heraus."""
    out: list[dict[str, Any]] = []
    for item in verlauf:
        try:
            zeitpunkt = datetime.fromisoformat(item["zeitpunkt"])
        except (KeyError, TypeError, ValueError):
            continue
        tag = day_id(zeitpunkt, opts)
        aktion = item.get("aktion")
        if aktion == "rueckgaengig":
            for i in range(len(out) - 1, -1, -1):
                alt = out[i]
                if (alt["platz"], alt["einnahme"], alt["tag"]) == (item.get("platz"), item.get("einnahme"), tag):
                    out.pop(i)
                    break
            continue
        if aktion not in (ST_GENOMMEN, ST_AUSGELASSEN):
            continue
        out.append(
            {
                "zeitpunkt": item["zeitpunkt"],
                "tag": tag,
                "platz": item.get("platz"),
                "name": str(item.get("name") or ""),
                "einnahme": str(item.get("einnahme") or ""),
                "dosis": float(item.get("dosis") or 0),
                "einheit": str(item.get("einheit") or ""),
                "aktion": aktion,
                "quelle": str(item.get("quelle") or ""),
                "benutzer": str(item.get("benutzer") or ""),
            }
        )
    return out


def protokoll_gruppen(einnahmen: list[dict[str, Any]], minuten: int = 5) -> list[dict[str, Any]]:
    """Fasst Einnahmen zusammen, die kurz nacheinander auf demselben Weg bestätigt wurden."""
    gruppen: list[dict[str, Any]] = []
    for e in einnahmen:
        zeitpunkt = datetime.fromisoformat(e["zeitpunkt"])
        kopf = {k: e[k] for k in ("tag", "einnahme", "aktion", "quelle", "benutzer")}
        for g in reversed(gruppen):
            if zeitpunkt - g["_von"] > timedelta(minutes=minuten):
                continue
            if all(g[k] == v for k, v in kopf.items()):
                break
        else:
            g = {**kopf, "_von": zeitpunkt, "_bis": zeitpunkt, "medikamente": []}
            gruppen.append(g)
        g["_bis"] = max(g["_bis"], zeitpunkt)
        g["medikamente"].append(
            {"platz": e["platz"], "name": e["name"], "dosis_text": fmt_dose(e["dosis"]), "einheit": e["einheit"]}
        )
    for g in gruppen:
        von, bis = g.pop("_von"), g.pop("_bis")
        text = f"{von:%H:%M}"
        if f"{bis:%H:%M}" != text:
            text += f"–{bis:%H:%M}"
        if von.date().isoformat() > g["tag"]:
            text += " (+1)"
        g["uhrzeit"] = text
        g["medikamente"].sort(key=lambda m: m["platz"] or 0)
    return gruppen
