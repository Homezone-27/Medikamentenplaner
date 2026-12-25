<p align="center"><img src="icon.png" width="128" alt="Medikamentenplaner"></p>

# Medikamentenplaner für Home Assistant

> ## ⚠️ Haftungsausschluss
>
> **Für die Einnahme von Medikamenten, die Dosierung, die Erinnerungen und Benachrichtigungen, die Bestands- und Reichweitenberechnung, die Nachbestell-Hinweise, den Medikationsplan (PDF/E-Mail) sowie für alle weiteren Funktionen dieser Integration wird keinerlei Haftung übernommen. Jeder Nutzer ist für die richtige und rechtzeitige Einnahme seiner Medikamente und für die Richtigkeit aller eingetragenen Daten selbst verantwortlich.**
>
> **Diese Integration ist kein Medizinprodukt und ersetzt weder ärztlichen noch pharmazeutischen Rat. Erinnerungen können ausbleiben, verspätet ankommen oder fehlerhaft sein (z. B. bei Ausfall von Home Assistant, Netzwerk, App oder E-Mail-Server). Maßgeblich ist immer der Medikationsplan von Arzt oder Apotheke.**
>
> **Mit der Installation und Nutzung erklärst du dich damit einverstanden.**

Medikamentenplan pro Person mit bis zu **10 Medikamenten**: Einnahme abhaken, Einnahme-Protokoll mit Uhrzeit, Bestand und Reichweite, Erinnerungen über beliebige Kanäle und Versand des Medikationsplans als PDF über **eigene SMTP-Zugangsdaten je Person**. Dazu gehört eine Dashboard-Karte, die du auf jedes Dashboard legen kannst.

## Installation

**Marketplace / HACS (empfohlen):** In Home Assistant unter **Einstellungen → Marketplace** (bzw. in HACS) nach **„Medikamentenplaner“** suchen und installieren.

**Falls die Suche ihn noch nicht findet:** Das Repository `https://github.com/Homezone-27/Medikamentenplaner` als benutzerdefiniertes Repository hinzufügen (Typ: Integration) und danach installieren.

**Manuell:** Kopiere den Ordner `custom_components/medikamentenplaner` nach `/config/custom_components/` (z. B. über Samba oder den File Editor) und starte Home Assistant neu.

> **Wichtig: Nach dem Kopieren (und nach jedem Update) Home Assistant neu starten** – z. B. **Einstellungen → System → Neu starten** oder per SSH `ha core restart`. Ohne Neustart wird die Integration nicht gefunden.

Danach: **Einstellungen → Geräte & Dienste → Integration hinzufügen → „Medikamentenplaner“**. Beim Anlegen jeder Person wird der Haftungsausschluss angezeigt und muss per Haken bestätigt werden, sonst lässt sich die Person nicht anlegen.

## Personen

**Jede Person ist ein eigener Eintrag derselben Integration.** Du installierst sie also nur einmal und legst weitere Personen über „Eintrag hinzufügen“ an. Jede Person hat ihre eigenen Medikamente, Zeiten, Erinnerungskanäle und E-Mail-Einstellungen. Eine Person kann man entfernen, ohne die anderen zu berühren.

Bei der ersten Person kannst du die bisherigen Helfer (`input_text.med_1_name` … `med_6`, Bestände und Erinnerungszeiten) automatisch übernehmen.

<p align="center"><img src="docs/screenshots/01_einrichtung.png" width="380" alt="Person anlegen mit Haftungsausschluss"></p>

## Einstellungen (Eintrag → Konfigurieren)

| Bereich | Inhalt |
|---|---|
| 💊 Medikamente | 10 Plätze: Name, Stärke, Einheit, Dosis morgens/mittags/abends/zur Nacht (¼-Schritte), Einnahmetage, Hinweis, Bestand, Packungsgröße, Nachbestell-Schwelle |
| 🕗 Zeiten | Tagesbeginn (Zurücksetzen), je Einnahmezeit „fällig ab“ und „Erinnerung“ |
| 🔔 Benachrichtigung | Dashboard-Meldung, beliebige `notify`-Dienste (Companion-App mit Knöpfen *Genommen/Ausgelassen*), `notify`-Entitäten (z. B. Tablet-Overlay), E-Mail, Wiederholung, Nachbestell-Meldung |
| 📖 Einnahme-Protokoll | Aufbewahrung (30 Tage bis 10 Jahre, Standard 1 Jahr) und ob „Bestätigt über“ und der Benutzer mitgespeichert werden |
| ✉️ E-Mail | SMTP-Server, Port, Verschlüsselung, Zugangsdaten, Absender, Antwort-an, Empfänger für Plan und Erinnerungen. Die Anmeldung wird beim Speichern geprüft. |
| 👤 Person | Name, Geburtsdatum (steht im PDF) |

Die Änderungen werden erst mit **„Speichern und schließen“** übernommen.

<table>
<tr>
<td align="center"><img src="docs/screenshots/02_menue.png" width="300" alt="Einstellungsmenü"><br><sub>Einstellungsmenü</sub></td>
<td align="center"><img src="docs/screenshots/03_medikamente.png" width="300" alt="Platzliste der Medikamente"><br><sub>Platzliste – belegte Plätze mit Dosis</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/04_medikament.png" width="300" alt="Medikament anlegen, oben"><br><sub>Medikament anlegen (Name, Stärke, Dosen)</sub></td>
<td align="center"><img src="docs/screenshots/05_medikament_2.png" width="300" alt="Medikament anlegen, unten"><br><sub>Einnahmetage, Hinweis, Bestand, Packung</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/06_benachrichtigung.png" width="300" alt="Erinnerungen und Benachrichtigungen"><br><sub>Erinnerungen &amp; Benachrichtigungen</sub></td>
<td align="center"><img src="docs/screenshots/07_email.png" width="300" alt="E-Mail-Versand"><br><sub>Eigene SMTP-Daten je Person</sub></td>
</tr>
</table>

## Entitäten je Person

- `sensor.medikamente_<person>_ubersicht`: Anzahl offener Dosen. In den Attributen steht der komplette Plan, aus dem die Karte liest.
- `sensor.…_nachste_einnahme`, `binary_sensor.…_uberfallig`, `binary_sensor.…_nachbestellen`
- Je Medikament: `sensor.…_<name>_status`, `sensor.…_<name>_reichweite`, `number.…_<name>_bestand`, `button.…_<name>_einnehmen`, ggf. `button.…_<name>_packung_auffullen`
- Mit E-Mail: `button.…_plan_per_e_mail_senden` und `text.…_plan_empfanger`

## Dashboard-Karten

Die Karten werden automatisch geladen. Auf einem beliebigen Dashboard: **Karte hinzufügen → „Medikamentenplaner“ suchen**, dann die Person wählen. Es gibt eine Gesamtkarte und jeden Teil auch als **eigene Karte**. So kannst du die Teile frei auf verschiedene Dashboards verteilen, z. B. „Offene Einnahmen“ aufs Küchen-Tablet und „Auffüllen“ ins Health-Dashboard.

| Karte in der Auswahl | Typ | Inhalt |
|---|---|---|
| Medikamentenplaner | `custom:medikamentenplaner-card` | Alles in einer Karte, Ansichten frei wählbar |
| … – Medikamentenplan | `custom:medikamentenplaner-plan-card` | Tabelle; Feld antippen → Genommen / Ausgelassen / Rückgängig |
| … – Offene Einnahmen | `custom:medikamentenplaner-einnahme-card` | Nur fällige Dosen mit großen Knöpfen |
| … – Wann genommen? | `custom:medikamentenplaner-verlauf-card` | Aufklappbare Tabelle: Uhrzeit, Medikamente, „Bestätigt über“ |
| … – Bestand & Reichweite | `custom:medikamentenplaner-bestand-card` | Bestand, pro Tag, Reichweite, leer am |
| … – Medikamente auffüllen | `custom:medikamentenplaner-auffuellen-card` | −/+, Wert eingeben, +Packung – wahlweise mit Schieberegler |
| … – Plan per E-Mail | `custom:medikamentenplaner-email-card` | Medikationsplan als PDF senden |

<p align="center"><img src="docs/screenshots/08_kartenauswahl.png" width="560" alt="Kartenauswahl mit allen Medikamentenplaner-Karten"><br><sub>Alle Karten in der Kartenauswahl</sub></p>

<p align="center"><img src="docs/screenshots/09_karteneditor.png" width="560" alt="Karteneditor mit Vorschau"><br><sub>Karteneditor mit Vorschau</sub></p>

<p align="center"><img src="docs/screenshots/karten.png" width="420" alt="Die einzelnen Karten des Medikamentenplaners (Beispieldaten)"><br><sub>Die Einzelkarten</sub></p>

Alle Karten haben dieselben Optionen: **Person**, **Titel** (optional) und **Kopfzeile anzeigen** (aus = nur der Inhalt, z. B. in Stacks). Die Gesamtkarte hat zusätzlich **Anzeigen**. Die Auffüllen-Karte (und die Gesamtkarte) bietet außerdem **Auffüllen: Eingabe per** – *Knöpfe −/+ und Zahlenfeld* (Standard) oder *Schieberegler*. Beim Schieberegler werden neuer Wert, Änderung und Reichweite schon während des Ziehens angezeigt; gespeichert wird beim Loslassen.

```yaml
# Einzelkarte
type: custom:medikamentenplaner-einnahme-card
config_entry: <im Editor wählen>
titel: Tabletten Max        # optional
kopfzeile: true             # optional

# Gesamtkarte
type: custom:medikamentenplaner-card
config_entry: <im Editor wählen>
ansichten: [plan, einnahme, verlauf, bestand, auffuellen, email]
quelle: Küche               # optional, Name im Einnahme-Protokoll
eingabe: schieberegler      # optional, Standard: knoepfe
```

### Wann genommen? (Einnahme-Protokoll)

Jede Bestätigung wird mit Uhrzeit gespeichert. Die Spalte **„Bestätigt über“** passt sich deinem Haushalt an – es gibt keine festen Geräte oder Dashboards:

| Abgehakt über … | Steht im Protokoll als |
|---|---|
| eine Medikamentenplaner-Karte | der Name, den du **in dieser Karte** einträgst (Feld „Name dieser Karte im Protokoll“), z. B. „Küche“ oder „Handy“. Leer = „Dashboard“ |
| Knopf in der Push-Nachricht | „App“ |
| Button-Entität | „Taste“ |
| eigene Automation / Skript | der Text aus dem Dienst-Feld `quelle`, z. B. „NFC-Tag“. Leer = „Automation“ (bzw. „Dashboard“, wenn ein Benutzer den Dienst auslöst) |

<p align="center"><img src="docs/screenshots/10_wann_genommen.png" width="420" alt="Karte „Wann genommen?“ mit aufgeklapptem Einnahme-Protokoll (Beispieldaten)"><br><sub>Karte „Wann genommen?“ – aufgeklappt</sub></p>

Einstellungen der Karte:

- **Spalte „Bestätigt über“**: Name, angemeldeter Benutzer, beides oder ausblenden
- **Zeitraum**: 1 bis 365 Tage (Standard 14)
- **Tabelle immer aufgeklappt**: ohne die Zeile zum Auf- und Zuklappen

```yaml
type: custom:medikamentenplaner-verlauf-card
config_entry: <im Editor wählen>
verlauf_tage: 14
verlauf_ueber: quelle       # quelle | benutzer | beides | aus
verlauf_offen: false
```

Beim Versand des Plans lässt sich das Protokoll als **zweites PDF** anhängen. Rückgängig gemachte Haken erscheinen nicht, nicht bestätigte Einnahmen ebenfalls nicht.

### Karte wird nicht gefunden?

- **Nach dem Neustart den Browser neu laden mit Strg+F5** (bzw. in der App: Einstellungen der Companion-App → „Frontend-Cache leeren“). Die Karte wird beim Start von Home Assistant geladen; der Browser hält sonst noch die alte Version.
- **Nicht mit der „Mediensteuerung“-Karte verwechseln!** Beim Suchen nach „Medi…“ steht die eingebaute Mediensteuerung (für Lautsprecher/Fernseher) oft ganz oben. Sie meldet dann „Specify an entity from within the media_player domain“. Die richtigen Karten beginnen mit **„Medikamentenplaner“** und stehen unter „Benutzerdefiniert“.
- Es muss mindestens **eine Person angelegt** sein, sonst zeigt die Karte „Person nicht gefunden“.
- Notfalls die Karte im **Code-Editor** einfügen und danach im visuellen Editor die Person wählen:

```yaml
type: custom:medikamentenplaner-card
ansichten: [plan, einnahme, bestand]
```

## Dienste

`medikamentenplaner.einnehmen`, `alle_einnehmen`, `rueckgaengig`, `bestand_setzen`, `auffuellen`, `plan_senden`, `erinnerung_senden` (zum Testen), `bestand_pruefen`, `protokoll_abrufen` (liefert die Einnahmen als Antwort). Jeder Dienst braucht `config_entry_id`, also die Person.

**Ereignisse für eigene Automationen:** `medikamentenplaner_erinnerung` und `medikamentenplaner_einnahme`.

## Hinweise

- Alle Screenshots zeigen eine Demo-Person mit Beispieldaten.

- Das Icon liegt in `custom_components/medikamentenplaner/brand/` und wird ab Home Assistant 2026.3 automatisch angezeigt.

- Bestände, Abhak-Status und Einnahme-Protokoll liegen in `.storage/medikamentenplaner.<eintrag>` und sind damit im HA-Backup enthalten.
- Das PDF wird ohne Zusatzbibliotheken erzeugt.
- Bei Gmail, Outlook und ähnlichen Diensten brauchst du in der Regel ein **App-Passwort**.

---

**Haftungsausschluss: Nutzung auf eigene Verantwortung. Für Einnahme, Dosierung, Erinnerungen, Benachrichtigungen und alle weiteren Funktionen wird keinerlei Haftung übernommen.**
