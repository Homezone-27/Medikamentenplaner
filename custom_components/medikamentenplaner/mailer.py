"""E-Mail-Versand (eigene SMTP-Einstellungen) und PDF-Erzeugung ohne Fremdbibliotheken.

Alle Funktionen hier sind blockierend und werden im Executor ausgeführt.
"""

from __future__ import annotations

import smtplib
import ssl
from datetime import date
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape
from typing import Any

from .const import (
    CONF_ABSENDER,
    CONF_ABSENDER_NAME,
    CONF_ANTWORT_AN,
    CONF_SMTP_BENUTZER,
    CONF_SMTP_PASSWORT,
    CONF_SMTP_PORT,
    CONF_SMTP_SERVER,
    CONF_SMTP_VERSCHLUESSELUNG,
    M_HINWEIS,
    M_NAME,
    M_STAERKE,
    M_WOCHENTAGE,
    WOCHENTAGE,
    ZEIT_LABEL,
    ZEITEN,
)
from .logic import dose, fmt_dose


class MailError(Exception):
    """Fehler beim Mailversand."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(detail or key)
        self.key = key  # cannot_connect | invalid_auth | send_failed


# --------------------------------------------------------------------------- SMTP


def _connect(opts: dict[str, Any], timeout: int = 20) -> smtplib.SMTP:
    server = str(opts.get(CONF_SMTP_SERVER) or "").strip()
    port = int(opts.get(CONF_SMTP_PORT) or 587)
    mode = opts.get(CONF_SMTP_VERSCHLUESSELUNG) or "starttls"
    ctx = ssl.create_default_context()
    try:
        if mode == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(server, port, timeout=timeout, context=ctx)
        else:
            smtp = smtplib.SMTP(server, port, timeout=timeout)
            smtp.ehlo()
            if mode == "starttls":
                smtp.starttls(context=ctx)
                smtp.ehlo()
    except (OSError, smtplib.SMTPException) as err:
        raise MailError("cannot_connect", str(err)) from err
    user = str(opts.get(CONF_SMTP_BENUTZER) or "").strip()
    if user:
        try:
            smtp.login(user, str(opts.get(CONF_SMTP_PASSWORT) or ""))
        except smtplib.SMTPAuthenticationError as err:
            smtp.close()
            raise MailError("invalid_auth", str(err)) from err
        except (OSError, smtplib.SMTPException) as err:
            smtp.close()
            raise MailError("cannot_connect", str(err)) from err
    return smtp


def test_login(opts: dict[str, Any]) -> None:
    """Verbindung und Anmeldung prüfen (für den Optionsdialog)."""
    smtp = _connect(opts, timeout=15)
    try:
        smtp.quit()
    except smtplib.SMTPException:
        pass


def send_mail(
    opts: dict[str, Any],
    to: list[str],
    subject: str,
    text: str,
    html: str | None = None,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> None:
    """Mail senden. attachments: (Dateiname, Daten, MIME-Typ)."""
    sender = str(opts.get(CONF_ABSENDER) or opts.get(CONF_SMTP_BENUTZER) or "").strip()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((str(opts.get(CONF_ABSENDER_NAME) or ""), sender))
    msg["To"] = ", ".join(to)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] or None)
    reply = str(opts.get(CONF_ANTWORT_AN) or "").strip()
    if reply:
        msg["Reply-To"] = reply
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments or []:
        main, sub = mime.split("/", 1)
        msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
    smtp = _connect(opts)
    try:
        smtp.send_message(msg, from_addr=sender, to_addrs=to)
    except (OSError, smtplib.SMTPException) as err:
        raise MailError("send_failed", str(err)) from err
    finally:
        try:
            smtp.quit()
        except (OSError, smtplib.SMTPException):
            pass


# --------------------------------------------------------------------------- Plan-Inhalt


def _tage_text(med: dict[str, Any]) -> str:
    tage = med.get(M_WOCHENTAGE) or WOCHENTAGE
    if len(tage) == 7:
        return "täglich"
    return ", ".join(t.capitalize() for t in WOCHENTAGE if t in tage)


def plan_rows(meds: dict[int, dict[str, Any]]) -> list[list[str]]:
    rows = []
    for med in meds.values():
        rows.append(
            [
                str(med.get(M_NAME) or ""),
                str(med.get(M_STAERKE) or ""),
                *[(fmt_dose(dose(med, z)) if dose(med, z) > 0 else "–") for z in ZEITEN],
                str(med.get(M_HINWEIS) or ""),
                _tage_text(med),
            ]
        )
    return rows


PLAN_HEADER = ["Medikament", "Stärke", *[ZEIT_LABEL[z] for z in ZEITEN], "Hinweis", "Einnahme"]


def plan_text(person: str, geb: str, stand: str, meds: dict[int, dict[str, Any]]) -> str:
    lines = [f"Medikationsplan für {person}"]
    if geb:
        lines.append(f"Geburtsdatum: {geb}")
    lines += [f"Stand: {stand}", ""]
    for r in plan_rows(meds):
        dosen = " - ".join(r[2:6])
        extra = " · ".join(x for x in (r[1], r[6], r[7]) if x)
        lines.append(f"{r[0]}: {dosen}" + (f"  ({extra})" if extra else ""))
    if not meds:
        lines.append("Keine Medikamente eingetragen.")
    lines += ["", "(Morgens - Mittags - Abends - Zur Nacht)"]
    return "\n".join(lines)


def plan_html(person: str, geb: str, stand: str, meds: dict[int, dict[str, Any]]) -> str:
    th = "".join(
        f'<th style="padding:6px 8px;border:1px solid #ccc;background:#eef3f8;text-align:{"left" if i in (0, 1, 6, 7) else "center"}">{escape(h)}</th>'
        for i, h in enumerate(PLAN_HEADER)
    )
    body = ""
    for r in plan_rows(meds):
        tds = "".join(
            f'<td style="padding:6px 8px;border:1px solid #ccc;text-align:{"left" if i in (0, 1, 6, 7) else "center"}">'
            f'{"<b>" + escape(v) + "</b>" if i == 0 else escape(v)}</td>'
            for i, v in enumerate(r)
        )
        body += f"<tr>{tds}</tr>"
    if not body:
        body = f'<tr><td colspan="{len(PLAN_HEADER)}" style="padding:8px">Keine Medikamente eingetragen.</td></tr>'
    geb_html = f"<br>Geburtsdatum: {escape(geb)}" if geb else ""
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px">'
        f"<h2 style=\"margin:0 0 6px\">Medikationsplan</h2>"
        f"<p style=\"margin:0 0 12px\">für <b>{escape(person)}</b>{geb_html}<br>Stand: {escape(stand)}</p>"
        f'<table style="border-collapse:collapse">{"<tr>" + th + "</tr>"}{body}</table>'
        '<p style="color:#888;font-size:12px">Der Plan ist zusätzlich als PDF angehängt.</p></div>'
    )


# --------------------------------------------------------------------------- Minimaler PDF-Writer


def _pdf_str(text: str) -> str:
    data = text.encode("cp1252", "replace").decode("latin-1")
    return data.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _text_width(text: str, size: float, bold: bool = False) -> float:
    # Näherung für Helvetica (reicht für Spaltenumbruch)
    narrow = set("il.,:;|!'ftjrI ½¼¾")
    wide = set("mwMWOQGDHNU@%")
    w = 0.0
    for ch in text:
        w += 0.28 if ch in narrow else 0.83 if ch in wide else 0.62 if ch.isupper() else 0.54
    return w * size * (1.06 if bold else 1.0)


def _wrap(text: str, width: float, size: float, bold: bool = False) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if _text_width(trial, size, bold) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


class _Pdf:
    W, H = 842.0, 595.0  # A4 quer

    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.new_page()

    def new_page(self) -> None:
        self.pages.append([])

    @property
    def ops(self) -> list[str]:
        return self.pages[-1]

    def text(self, x: float, y: float, txt: str, size: float = 10, bold: bool = False, gray: float = 0) -> None:
        font = "F2" if bold else "F1"
        self.ops.append(
            f"BT {gray:.2f} g /{font} {size:.1f} Tf {x:.1f} {self.H - y:.1f} Td ({_pdf_str(txt)}) Tj ET"
        )

    def rect(self, x: float, y: float, w: float, h: float, fill: float | None = None) -> None:
        ry = self.H - y - h
        if fill is not None:
            self.ops.append(f"{fill:.2f} g {x:.1f} {ry:.1f} {w:.1f} {h:.1f} re f")
        self.ops.append(f"0.6 G 0.6 w {x:.1f} {ry:.1f} {w:.1f} {h:.1f} re S")

    def build(self) -> bytes:
        objs: list[bytes] = []

        def add(body: str | bytes) -> int:
            objs.append(body.encode("latin-1") if isinstance(body, str) else body)
            return len(objs)

        add("<< /Type /Catalog /Pages 2 0 R >>")
        add("PAGES")  # Platzhalter
        f1 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        kids = []
        for ops in self.pages:
            stream = "\n".join(ops).encode("latin-1")
            cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
            pid = add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.W:.0f} {self.H:.0f}] "
                f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {cid} 0 R >>"
            )
            kids.append(pid)
        objs[1] = (
            f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
        ).encode("latin-1")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(objs, start=1):
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)


def plan_pdf(person: str, geb: str, stand: str, meds: dict[int, dict[str, Any]]) -> bytes:
    pdf = _Pdf()
    margin = 40.0
    widths = [170, 80, 62, 62, 62, 62, 150, 114]  # Summe 762 = 842 - 2*40
    size = 10.0
    line_h = 13.0

    def header() -> float:
        pdf.text(margin, 52, "Medikationsplan", 20, bold=True)
        info = f"für {person}" + (f"   ·   geb. {geb}" if geb else "") + f"   ·   Stand: {stand}"
        pdf.text(margin, 74, info, 11)
        y = 92.0
        x = margin
        for i, (w, h) in enumerate(zip(widths, PLAN_HEADER)):
            pdf.rect(x, y, w, 22, fill=0.91)
            tx = x + (w - _text_width(h, size, True)) / 2 if 2 <= i <= 5 else x + 5
            pdf.text(tx, y + 15, h, size, bold=True)
            x += w
        return y + 22

    y = header()
    rows = plan_rows(meds) or [["Keine Medikamente eingetragen.", "", "", "", "", "", "", ""]]
    for row in rows:
        cells = [
            _wrap(v, w - 10, size, bold=(i == 0)) for i, (v, w) in enumerate(zip(row, widths))
        ]
        h = max(len(c) for c in cells) * line_h + 10
        if y + h > pdf.H - 50:
            pdf.new_page()
            y = header()
        x = margin
        for i, (lines, w) in enumerate(zip(cells, widths)):
            pdf.rect(x, y, w, h)
            centered = 2 <= i <= 5
            for n, line in enumerate(lines):
                tx = x + (w - _text_width(line, size + 1)) / 2 if centered else x + 5
                pdf.text(tx, y + 17 + n * line_h, line, size + (1 if centered else 0), bold=(i == 0))
            x += w
        y += h
    for idx in range(len(pdf.pages)):
        pdf.pages[idx].append(
            f"BT 0.50 g /F1 8.0 Tf {margin:.1f} 24.0 Td ({_pdf_str('Erstellt mit Home Assistant · Medikamentenplaner · Seite ' + str(idx + 1) + '/' + str(len(pdf.pages)))}) Tj ET"
        )
    return pdf.build()


def protokoll_pdf(
    person: str, geb: str, zeitraum: str, gruppen: list[dict[str, Any]], mit_quelle: bool = True
) -> bytes:
    """Tabelle der bestätigten Einnahmen. gruppen: Ergebnis von logic.protokoll_gruppen."""
    pdf = _Pdf()
    margin = 40.0
    size, line_h = 10.0, 13.0
    kopf = ["Datum", "Tageszeit", "Uhrzeit", "Medikamente", "Status"]
    widths = [90, 75, 110, 407, 80]
    if mit_quelle:
        kopf.append("Bestätigt über")
        widths = [90, 75, 110, 287, 80, 120]

    def header() -> float:
        pdf.text(margin, 52, "Einnahme-Protokoll", 20, bold=True)
        info = f"für {person}" + (f"   ·   geb. {geb}" if geb else "") + f"   ·   {zeitraum}"
        pdf.text(margin, 74, info, 11)
        x = margin
        for w, h in zip(widths, kopf):
            pdf.rect(x, 92.0, w, 22, fill=0.91)
            pdf.text(x + 5, 107.0, h, size, bold=True)
            x += w
        return 114.0

    y = header()
    vorher = None
    for g in gruppen:
        meds: list[str] = []
        for m in g["medikamente"]:
            meds += _wrap(f"{m['name']}: {m['dosis_text']} {m['einheit']}".strip(), widths[3] - 10, size)
        jahr, monat, tag = g["tag"].split("-")
        wtag = WOCHENTAGE[date.fromisoformat(g["tag"]).weekday()].capitalize()
        h = max(len(meds), 1) * line_h + 10
        neue_seite = y + h > pdf.H - 60
        if neue_seite:
            pdf.new_page()
            y = header()
        zellen = [
            [f"{wtag} {tag}.{monat}.{jahr}"] if g["tag"] != vorher or neue_seite else [""],
            [ZEIT_LABEL.get(g["einnahme"], g["einnahme"])],
            [g["uhrzeit"]],
            meds,
            [g["aktion"]],
        ]
        if mit_quelle:
            zellen.append(_wrap(g["quelle"] or "–", widths[5] - 10, size))
            h2 = len(zellen[5]) * line_h + 10
            h = max(h, h2)
        vorher = g["tag"]
        x = margin
        for i, (lines, w) in enumerate(zip(zellen, widths)):
            pdf.rect(x, y, w, h)
            for n, line in enumerate(lines):
                pdf.text(x + 5, y + 17 + n * line_h, line, size, bold=i in (0, 2) or g["aktion"] == "ausgelassen" and i == 4)
            x += w
        y += h
    if not gruppen:
        pdf.text(margin + 5, y + 20, "Keine Einnahmen in diesem Zeitraum gespeichert.", size)
    hinweis = (
        "Uhrzeit = Zeitpunkt der Bestätigung in Home Assistant, (+1) = nach Mitternacht. "
        "Nicht bestätigte Einnahmen erscheinen nicht."
    )
    for idx, seite in enumerate(pdf.pages):
        fuss = f"Erstellt mit Home Assistant · Medikamentenplaner · Seite {idx + 1}/{len(pdf.pages)}"
        seite.append(f"BT 0.50 g /F1 8.0 Tf {margin:.1f} 36.0 Td ({_pdf_str(hinweis)}) Tj ET")
        seite.append(f"BT 0.50 g /F1 8.0 Tf {margin:.1f} 24.0 Td ({_pdf_str(fuss)}) Tj ET")
    return pdf.build()
