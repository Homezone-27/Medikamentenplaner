/* Medikamentenplaner – Dashboard-Karte
 * type: custom:medikamentenplaner-card
 * config_entry: <Eintrag der Person>      (Pflicht, im visuellen Editor wählbar)
 * titel: "Medikamente"                     (optional)
 * ansichten: [plan, einnahme, verlauf, bestand, auffuellen, email]
 * quelle: "Küche"                          (optional, Name im Protokoll unter "Bestätigt über")
 * verlauf_tage: 14 · verlauf_offen: false · verlauf_ueber: quelle | benutzer | beides | aus
 */
const MM_DOMAIN = "medikamentenplaner";
const MM_VIEWS = {
  plan: "Medikamentenplan (Tabelle, antippen zum Abhaken)",
  einnahme: "Offene Einnahmen (große Knöpfe)",
  verlauf: "Wann genommen? (Einnahme-Protokoll)",
  bestand: "Bestand & Reichweite",
  auffuellen: "Bestand auffüllen / korrigieren",
  email: "Plan per E-Mail senden",
};
const MM_VIEW_TITLE = {
  plan: "Medikamentenplan",
  einnahme: "Offene Einnahmen",
  verlauf: "Wann genommen?",
  bestand: "Bestand & Reichweite",
  auffuellen: "Medikamente auffüllen",
  email: "Plan per E-Mail",
};
const MM_VIEW_ICON = { plan: "📋", einnahme: "💊", verlauf: "🕒", bestand: "📦", auffuellen: "➕", email: "✉️" };
const MM_ICON = {
  genommen: "✅",
  ausgelassen: "⏭️",
  offen: "⬜",
  ueberfaellig: "🔴",
  spaeter: "⏳",
  keine: "",
};
const MM_STATUS_TEXT = {
  genommen: "genommen",
  ausgelassen: "ausgelassen",
  offen: "fällig",
  ueberfaellig: "überfällig",
  spaeter: "später fällig",
};

const MM_UEBER = [
  { value: "quelle", label: "Name der Karte / App / Automation" },
  { value: "benutzer", label: "Angemeldeter Benutzer" },
  { value: "beides", label: "Beides" },
  { value: "aus", label: "Spalte ausblenden" },
];

const mmEsc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmNum = (v) => String(Math.round(Number(v || 0) * 100) / 100).replace(".", ",");
const mmDate = (iso) => {
  if (!iso) return "–";
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
};

class MedikamentenplanerCard extends HTMLElement {
  static get fixedView() {
    return null;
  }

  static getConfigForm() {
    const schema = [
      { name: "config_entry", required: true, selector: { config_entry: { integration: MM_DOMAIN } } },
      { name: "titel", selector: { text: {} } },
      { name: "kopfzeile", selector: { boolean: {} } },
    ];
    if (!this.fixedView) {
      schema.push({
        name: "ansichten",
        selector: {
          select: {
            multiple: true,
            mode: "list",
            options: Object.entries(MM_VIEWS).map(([value, label]) => ({ value, label })),
          },
        },
      });
    }
    if (!this.fixedView || this.fixedView === "auffuellen") {
      schema.push({
        name: "eingabe",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "knoepfe", label: "Knöpfe −/+ und Zahlenfeld" },
              { value: "schieberegler", label: "Schieberegler" },
            ],
          },
        },
      });
    }
    if (!this.fixedView || this.fixedView === "plan" || this.fixedView === "einnahme") {
      schema.push({ name: "quelle", selector: { text: {} } });
    }
    if (!this.fixedView || this.fixedView === "verlauf") {
      schema.push(
        { name: "verlauf_ueber", selector: { select: { mode: "dropdown", options: MM_UEBER } } },
        { name: "verlauf_offen", selector: { boolean: {} } }
      );
    }
    if (!this.fixedView || this.fixedView === "verlauf" || this.fixedView === "email") {
      schema.push({
        name: "verlauf_tage",
        selector: { number: { min: 1, max: 365, mode: "box", unit_of_measurement: "Tage" } },
      });
    }
    return {
      schema,
      computeHelper: (s) =>
        ({
          quelle:
            "Frei wählbar, z. B. „Küche“ oder „Handy“. Steht im Protokoll bei allem, was über diese Karte abgehakt wird. Leer = „Dashboard“.",
        }[s.name]),
      computeLabel: (s) =>
        ({
          config_entry: "Person",
          titel: "Titel (optional)",
          kopfzeile: "Kopfzeile mit Titel anzeigen",
          ansichten: "Anzeigen",
          eingabe: "Auffüllen: Eingabe per",
          quelle: "Name dieser Karte im Protokoll („Bestätigt über“)",
          verlauf_ueber: "Protokoll: Spalte „Bestätigt über“",
          verlauf_offen: "Protokoll: Tabelle immer aufgeklappt",
          verlauf_tage: "Protokoll: Zeitraum",
        }[s.name]),
    };
  }

  static getStubConfig(hass) {
    const st = Object.values(hass.states).find((s) => s.attributes.medmgr_typ === "uebersicht");
    const cfg = { config_entry: st ? st.attributes.medmgr_entry_id : "", kopfzeile: true };
    if (!this.fixedView) cfg.ansichten = ["plan", "einnahme", "bestand"];
    return cfg;
  }

  setConfig(config) {
    if (!config) throw new Error("Ungültige Konfiguration");
    const fixed = this.constructor.fixedView;
    this._config = { ansichten: ["plan", "einnahme", "bestand"], kopfzeile: true, ...config };
    if (fixed) this._config.ansichten = [fixed];
    this._sel = null;
    this._sig = null;
    this._auf = !!this._config.verlauf_offen;
    this._vKey = null;
    this._verlauf = null;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._onChange(ev));
      this.shadowRoot.addEventListener("input", (ev) => this._onInput(ev));
    }
    this._render(true);
  }

  set hass(hass) {
    this._hass = hass;
    this._render(false);
  }

  getCardSize() {
    return 2 + (this._data()?.medikamente?.length || 1);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _sensor() {
    if (!this._hass || !this._config) return null;
    if (this._config.entity) return this._hass.states[this._config.entity] || null;
    return (
      Object.values(this._hass.states).find(
        (s) => s.attributes.medmgr_typ === "uebersicht" && s.attributes.medmgr_entry_id === this._config.config_entry
      ) || null
    );
  }

  _data() {
    return this._sensor()?.attributes || null;
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  async _call(service, data, okMsg) {
    try {
      const d = this._data();
      await this._hass.callService(MM_DOMAIN, service, { config_entry_id: d.medmgr_entry_id, ...data });
      if (okMsg) this._toast(okMsg);
    } catch (err) {
      this._toast(`Fehler: ${err.message || err}`);
    }
  }

  _quelle() {
    const quelle = String(this._config.quelle || "").trim();
    return quelle ? { quelle } : {};
  }

  _tage() {
    return Math.min(365, Math.max(1, Math.round(Number(this._config.verlauf_tage) || 14)));
  }

  // Tabelle nur laden, wenn sie sichtbar ist und sich etwas geändert hat
  async _ladeVerlauf(d) {
    const key = [d.medmgr_entry_id, this._tage(), d.tag, d.verlauf_stand].join("|");
    if (key === this._vKey) return;
    this._vKey = key;
    let ergebnis;
    try {
      const antwort = await this._hass.callWS({
        type: "call_service",
        domain: MM_DOMAIN,
        service: "protokoll_abrufen",
        service_data: { config_entry_id: d.medmgr_entry_id, tage: this._tage() },
        return_response: true,
      });
      ergebnis = antwort.response;
    } catch (err) {
      ergebnis = { fehler: err.message || String(err) };
    }
    if (key !== this._vKey) return;
    this._verlauf = ergebnis;
    this._sig = null;
    this._render(false);
  }

  _onClick(ev) {
    const el = ev.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act;
    const platz = el.dataset.platz ? Number(el.dataset.platz) : undefined;
    const zeit = el.dataset.zeit;
    const med = (this._data()?.medikamente || []).find((m) => m.platz === platz);
    switch (act) {
      case "cell":
        this._sel = this._sel && this._sel.platz === platz && this._sel.zeit === zeit ? null : { platz, zeit };
        this._render(true);
        break;
      case "take":
        this._sel = null;
        this._call("einnehmen", { platz, zeit, modus: "genommen", ...this._quelle() }, `${med?.name}: genommen`);
        break;
      case "skip":
        this._sel = null;
        this._call("einnehmen", { platz, zeit, modus: "ausgelassen", ...this._quelle() }, `${med?.name}: ausgelassen`);
        break;
      case "undo":
        this._sel = null;
        this._call("rueckgaengig", { platz, zeit }, `${med?.name}: zurückgesetzt`);
        break;
      case "close":
        this._sel = null;
        this._render(true);
        break;
      case "all":
        this._call("alle_einnehmen", { modus: "genommen", ...this._quelle() }, "Alle fälligen Dosen abgehakt");
        break;
      case "verlauf":
        this._auf = !this._auf;
        this._render(true);
        break;
      case "minus":
        this._call("bestand_setzen", { platz, wert: Math.max(0, Number(med.bestand) - 1) });
        break;
      case "plus":
        this._call("bestand_setzen", { platz, wert: Number(med.bestand) + 1 });
        break;
      case "pack":
        this._call("auffuellen", { platz }, `${med?.name}: Packung (+${mmNum(med.packungsgroesse)}) aufgefüllt`);
        break;
      case "mail": {
        const inp = this.shadowRoot.querySelector("#mm-mail");
        const empfaenger = (inp?.value || "").trim();
        const daten = empfaenger ? { empfaenger } : {};
        if (this._mitProtokoll) daten.protokoll_tage = this._tage();
        this._call("plan_senden", daten, "Medikationsplan wird gesendet …");
        break;
      }
      default:
        break;
    }
  }

  _onChange(ev) {
    const el = ev.target;
    if (el.id === "mm-prot") this._mitProtokoll = el.checked;
    if (el.dataset?.act === "stock" || el.dataset?.act === "slide") {
      const wert = Number(String(el.value).replace(",", "."));
      if (!Number.isNaN(wert) && wert >= 0) this._call("bestand_setzen", { platz: Number(el.dataset.platz), wert });
      // Fokus lösen, damit die Karte den neuen Stand sofort wieder zeichnen darf
      if (el.dataset.act === "slide") el.blur();
    }
  }

  // Während des Ziehens: Wert und Reichweite live anzeigen, noch nichts speichern
  _onInput(ev) {
    const el = ev.target;
    if (el.dataset?.act !== "slide") return;
    const platz = Number(el.dataset.platz);
    const med = (this._data()?.medikamente || []).find((m) => m.platz === platz);
    const wert = Number(el.value);
    const row = el.closest(".srow");
    if (!row) return;
    const val = row.querySelector(".sval");
    if (val) {
      const diff = wert - Number(med?.bestand || 0);
      val.innerHTML = `${mmNum(wert)}${diff ? ` <span class="tiny">(${diff > 0 ? "+" : "−"}${mmNum(Math.abs(diff))})</span>` : ""}`;
    }
    const info = row.querySelector(".sinfo");
    if (info && med?.pro_tag > 0) info.textContent = `reicht ${Math.floor(wert / med.pro_tag)} Tage`;
    this._fillSlider(el);
  }

  _sliderMax(m) {
    const base = Math.max(Number(m.bestand) * 1.5, Number(m.packungsgroesse) * 3, 30);
    return Math.ceil(base / 10) * 10;
  }

  _fillSlider(el) {
    const pct = (Number(el.value) / Number(el.max || 1)) * 100;
    el.style.setProperty("--pct", `${Math.min(100, pct)}%`);
  }

  _render(force) {
    if (!this.shadowRoot || !this._config) return;
    const st = this._sensor();
    const sig = st ? st.last_updated + JSON.stringify(st.attributes) : "none";
    if (!force && sig === this._sig) return;
    // Nicht neu zeichnen, während in ein Eingabefeld getippt wird
    if (!force && this.shadowRoot.activeElement && this.shadowRoot.activeElement.tagName === "INPUT") return;
    this._sig = sig;

    if (!this._hass) {
      this.shadowRoot.innerHTML = "";
      return;
    }
    if (!st) {
      this.shadowRoot.innerHTML = `<ha-card><div class="pad">Medikamentenplaner: Person nicht gefunden. Bitte im Karten-Editor eine Person wählen.</div></ha-card>${this._style()}`;
      return;
    }
    const d = st.attributes;
    const views = this._config.ansichten || [];
    const zeiten = (d.zeiten || []).filter((z) => z.aktiv);
    const meds = d.medikamente || [];
    const fixed = this.constructor.fixedView;
    const titel = this._config.titel || (fixed ? `${MM_VIEW_TITLE[fixed]} – ${d.person}` : `Medikamente ${d.person}`);
    let next = "";
    if (d.naechste_einnahme) {
      const t = new Date(d.naechste_einnahme);
      next = `Nächste: ${t.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })} Uhr`;
    }
    const sub = d.offen.length
      ? `<span class="warn">${d.offen.length} offen</span>${next ? " · " + next : ""}`
      : next || "Alles erledigt";

    const showSub = !fixed || fixed === "plan" || fixed === "einnahme";
    let html = `<ha-card class="${fixed ? "single" : ""}">`;
    if (this._config.kopfzeile !== false) {
      html += `<div class="head"><div class="title">${fixed ? MM_VIEW_ICON[fixed] : "💊"} ${mmEsc(titel)}</div>${
        showSub ? `<div class="sub">${sub}</div>` : ""
      }</div>`;
    }
    if (!meds.length) {
      html += `<div class="pad muted">Noch keine Medikamente eingetragen (Einstellungen → Geräte & Dienste → Medikamentenplaner → Konfigurieren).</div>`;
    }
    if (meds.length && views.includes("plan")) html += this._plan(meds, zeiten);
    if (meds.length && views.includes("einnahme")) html += this._einnahme(meds, zeiten);
    if (views.includes("verlauf")) html += this._verlaufHtml(d);
    if (meds.length && views.includes("bestand")) html += this._bestand(meds);
    if (meds.length && views.includes("auffuellen")) html += this._auffuellen(meds);
    if (views.includes("email")) html += this._email(d);
    html += `</ha-card>${this._style()}`;
    this.shadowRoot.innerHTML = html;
  }

  _plan(meds, zeiten) {
    let h = `<div class="sec"><div class="sec-t">Medikamentenplan</div><table class="plan"><tr><th class="l">Medikament</th>`;
    zeiten.forEach((z) => (h += `<th>${mmEsc(z.label)}<div class="tiny">${z.erinnerung}</div></th>`));
    h += `</tr>`;
    meds.forEach((m) => {
      h += `<tr><td class="l"><b>${mmEsc(m.name)}</b>${m.staerke ? ` <span class="muted">${mmEsc(m.staerke)}</span>` : ""}${
        m.hinweis ? `<div class="tiny">${mmEsc(m.hinweis)}</div>` : ""
      }${m.tage !== "täglich" ? `<div class="tiny">${mmEsc(m.tage)}</div>` : ""}</td>`;
      zeiten.forEach((z) => {
        const s = m.status[z.key];
        if (s === "keine") {
          h += `<td class="muted">–</td>`;
        } else {
          const sel = this._sel && this._sel.platz === m.platz && this._sel.zeit === z.key;
          h += `<td class="cell ${s}${sel ? " sel" : ""}" data-act="cell" data-platz="${m.platz}" data-zeit="${z.key}" title="${
            MM_STATUS_TEXT[s] || ""
          }">${mmEsc(m.dosen_text[z.key])} ${MM_ICON[s]}</td>`;
        }
      });
      h += `</tr>`;
      if (this._sel && this._sel.platz === m.platz) {
        const s = m.status[this._sel.zeit];
        const z = zeiten.find((x) => x.key === this._sel.zeit);
        const a = `data-platz="${m.platz}" data-zeit="${this._sel.zeit}"`;
        h += `<tr><td colspan="${zeiten.length + 1}"><div class="bar"><span>${mmEsc(m.name)} · ${mmEsc(z?.label)} (${
          MM_STATUS_TEXT[s] || s
        })</span>`;
        if (s === "genommen" || s === "ausgelassen") {
          h += `<button data-act="undo" ${a}>↩︎ Rückgängig</button>`;
        } else {
          h += `<button class="ok" data-act="take" ${a}>✓ Genommen</button><button data-act="skip" ${a}>Ausgelassen</button>`;
        }
        h += `<button class="x" data-act="close">✕</button></div></td></tr>`;
      }
    });
    h += `</table><div class="tiny legend">✅ genommen · ⏭️ ausgelassen · ⬜ fällig · 🔴 überfällig · ⏳ später · Feld antippen zum Abhaken</div></div>`;
    return h;
  }

  _einnahme(meds, zeiten) {
    const items = [];
    zeiten.forEach((z) =>
      meds.forEach((m) => {
        const s = m.status[z.key];
        if (s === "offen" || s === "ueberfaellig") items.push({ m, z, s });
      })
    );
    let h = `<div class="sec"><div class="sec-t">Offene Einnahmen</div>`;
    if (!items.length) return h + `<div class="muted">Gerade ist nichts fällig. 👍</div></div>`;
    items.forEach(({ m, z, s }) => {
      const a = `data-platz="${m.platz}" data-zeit="${z.key}"`;
      h += `<div class="row ${s}"><div class="grow"><b>${mmEsc(m.name)}</b> · ${mmEsc(z.label)} · ${mmEsc(
        m.dosen_text[z.key]
      )} ${mmEsc(m.einheit)}${s === "ueberfaellig" ? ' <span class="warn">überfällig</span>' : ""}</div>
        <button class="ok" data-act="take" ${a}>✓</button><button data-act="skip" ${a} title="Ausgelassen">⏭</button></div>`;
    });
    if (items.length > 1) h += `<button class="ok wide" data-act="all">✓ Alle fälligen genommen</button>`;
    return h + `</div>`;
  }

  _verlaufHtml(d) {
    const t = d.letzte_bestaetigung ? new Date(d.letzte_bestaetigung) : null;
    const zuletzt = t
      ? `Zuletzt bestätigt: ${t.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${t.toLocaleTimeString(
          "de-DE",
          { hour: "2-digit", minute: "2-digit" }
        )} Uhr`
      : "Noch keine Einnahme gespeichert";
    let h = `<div class="sec"><div class="sec-t">Wann genommen?</div>`;
    if (!this._config.verlauf_offen) {
      h += `<button class="klapp" data-act="verlauf" aria-expanded="${this._auf}"><span class="grow">${zuletzt}</span><span>${
        this._auf ? "zuklappen ▲" : "Tabelle ▼"
      }</span></button>`;
    }
    if (!this._auf) return h + `</div>`;
    this._ladeVerlauf(d);
    const v = this._verlauf;
    if (!v) return h + `<div class="muted">Wird geladen …</div></div>`;
    if (v.fehler) return h + `<div class="warn">Protokoll nicht verfügbar: ${mmEsc(v.fehler)}</div></div>`;
    if (!v.gruppen.length) return h + `<div class="muted">Keine Einnahmen in den letzten ${this._tage()} Tagen.</div></div>`;
    const art = this._config.verlauf_ueber || "quelle";
    const ueber = (g) =>
      (art === "beides" ? [g.quelle, g.benutzer] : [art === "benutzer" ? g.benutzer : g.quelle])
        .filter(Boolean)
        .map(mmEsc)
        .join("<br>") || "–";
    const spalten = art === "aus" ? 2 : 3;
    h += `<table class="plan log"><tr><th class="l">Uhrzeit</th><th class="l">Medikamente</th>${
      spalten === 3 ? `<th class="l">${art === "benutzer" ? "Von" : "Über"}</th>` : ""
    }</tr>`;
    let tag = "";
    v.gruppen.forEach((g) => {
      if (g.tag !== tag) {
        tag = g.tag;
        const datum = new Date(`${tag}T12:00:00`).toLocaleDateString("de-DE", {
          weekday: "short",
          day: "2-digit",
          month: "2-digit",
        });
        h += `<tr class="tag"><td class="l" colspan="${spalten}"><b>${datum}</b></td></tr>`;
      }
      h += `<tr><td class="l uhr">${mmEsc(g.uhrzeit)}<div class="tiny">${mmEsc(g.einnahme_label)}</div></td><td class="l">${
        g.aktion === "ausgelassen" ? '<div class="warn">ausgelassen</div>' : ""
      }${g.medikamente
        .map((m) => `${mmEsc(m.name)} <span class="muted">${mmEsc(m.dosis_text)} ${mmEsc(m.einheit)}</span>`)
        .join("<br>")}</td>${spalten === 3 ? `<td class="l">${ueber(g)}</td>` : ""}</tr>`;
    });
    return (
      h +
      `</table><div class="tiny legend">Letzte ${this._tage()} Tage · Uhrzeit der Bestätigung · (+1) = nach Mitternacht · nicht bestätigte Einnahmen erscheinen nicht</div></div>`
    );
  }

  _bestand(meds) {
    let h = `<div class="sec"><div class="sec-t">Bestand & Reichweite</div><table class="plan"><tr><th class="l">Medikament</th><th>Bestand</th><th>pro Tag</th><th>Reicht</th><th>Leer am</th></tr>`;
    meds.forEach((m) => {
      const r = m.reichweite;
      h += `<tr class="${m.warnung ? "lowrow" : ""}"><td class="l">${mmEsc(m.name)}</td><td>${mmNum(m.bestand)}</td><td>${mmNum(
        m.pro_tag
      )}</td><td>${r === null ? "–" : `${r} Tage${m.warnung ? " ⚠️" : ""}`}</td><td>${r === null ? "–" : mmDate(m.leer_am)}</td></tr>`;
    });
    return h + `</table></div>`;
  }

  _auffuellenSlider(meds) {
    let h = `<div class="sec"><div class="sec-t">Bestand auffüllen</div>`;
    meds.forEach((m) => {
      const a = `data-platz="${m.platz}"`;
      const days = m.reichweite;
      const cls = days === null ? "" : days < (m.warnschwelle || 14) ? "low" : days < 30 ? "mid" : "good";
      const max = this._sliderMax(m);
      const pct = Math.min(100, (Number(m.bestand) / max) * 100);
      h += `<div class="srow row ${cls}">
        <div class="stop"><div class="grow"><b>${mmEsc(m.name)}</b><div class="tiny sinfo">${
          days === null ? "" : `reicht ${days} Tage`
        }</div></div><div class="sval">${mmNum(m.bestand)}</div><div class="tiny">${mmEsc(m.einheit || "")}</div></div>
        <div class="sbot">
          <button class="sm" data-act="minus" ${a}>−</button>
          <input class="slider" type="range" min="0" max="${max}" step="1" value="${Number(m.bestand)}" style="--pct:${pct}%" data-act="slide" ${a}>
          <button class="sm" data-act="plus" ${a}>+</button>
          ${m.packungsgroesse > 0 ? `<button class="ok sm" data-act="pack" ${a} title="Packung hinzufügen">+${mmNum(m.packungsgroesse)}</button>` : ""}
        </div>
      </div>`;
    });
    return h + `</div>`;
  }

  _auffuellen(meds) {
    if (this._config.eingabe === "schieberegler") return this._auffuellenSlider(meds);
    let h = `<div class="sec"><div class="sec-t">Bestand auffüllen</div>`;
    meds.forEach((m) => {
      const a = `data-platz="${m.platz}"`;
      const days = m.reichweite;
      const cls = days === null ? "" : days < (m.warnschwelle || 14) ? "low" : days < 30 ? "mid" : "good";
      h += `<div class="row ${cls}"><div class="grow"><b>${mmEsc(m.name)}</b><div class="tiny">${
        days === null ? "" : `reicht ${days} Tage`
      }</div></div>
        <button data-act="minus" ${a}>−</button>
        <input class="num" type="number" min="0" step="0.25" value="${Number(m.bestand)}" data-act="stock" ${a}>
        <button data-act="plus" ${a}>+</button>
        ${m.packungsgroesse > 0 ? `<button class="ok" data-act="pack" ${a} title="Packung hinzufügen">+${mmNum(m.packungsgroesse)}</button>` : ""}
      </div>`;
    });
    return h + `</div>`;
  }

  _email(d) {
    if (!d.email_aktiv) {
      return `<div class="sec"><div class="sec-t">Plan per E-Mail</div><div class="muted">E-Mail ist für ${mmEsc(
        d.person
      )} nicht eingerichtet (Konfigurieren → E-Mail-Versand).</div></div>`;
    }
    return `<div class="sec"><div class="sec-t">Plan per E-Mail senden</div><div class="row">
      <input id="mm-mail" class="grow mail" type="email" placeholder="Empfänger" value="${mmEsc(d.plan_empfaenger || "")}">
      <button class="ok" data-act="mail">📄 Senden</button></div>
      <label class="tiny check"><input id="mm-prot" type="checkbox"${
        this._mitProtokoll ? " checked" : ""
      }> Einnahme-Protokoll der letzten ${this._tage()} Tage anhängen</label></div>`;
  }

  _style() {
    return `<style>
      ha-card{overflow:hidden}
      ha-card.single .sec-t{display:none}
      ha-card.single .sec{padding-top:12px}
      .pad{padding:16px}
      .head{padding:14px 16px 6px}
      .title{font-size:1.15em;font-weight:600}
      .sub{color:var(--secondary-text-color);font-size:.9em;margin-top:2px}
      .sec{padding:8px 16px 14px}
      .sec-t{font-weight:600;margin:6px 0 8px;color:var(--primary-text-color)}
      table.plan{width:100%;border-collapse:collapse;font-size:.95em}
      .plan th,.plan td{padding:6px 4px;text-align:center;border-bottom:1px solid var(--divider-color)}
      .plan th{font-weight:500;color:var(--secondary-text-color)}
      .plan .l{text-align:left}
      .cell{cursor:pointer;border-radius:8px;white-space:nowrap}
      .cell:hover{background:var(--secondary-background-color)}
      .cell.sel{outline:2px solid var(--primary-color)}
      .cell.ueberfaellig{color:var(--error-color);font-weight:600}
      .lowrow td{color:var(--error-color)}
      .tiny{font-size:.75em;color:var(--secondary-text-color)}
      .legend{margin-top:6px}
      .muted{color:var(--secondary-text-color)}
      .warn{color:var(--error-color);font-weight:600}
      .bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px;background:var(--secondary-background-color);border-radius:10px}
      .bar span{flex:1;min-width:140px;text-align:left}
      .row{display:flex;align-items:center;gap:6px;padding:6px 8px;margin-bottom:6px;border-radius:10px;background:var(--secondary-background-color)}
      .row.ueberfaellig,.row.low{border-left:4px solid var(--error-color)}
      .row.offen,.row.mid{border-left:4px solid var(--warning-color,#ff9800)}
      .row.good{border-left:4px solid var(--success-color,#4caf50)}
      .grow{flex:1;min-width:0}
      button{font:inherit;cursor:pointer;border:none;border-radius:8px;padding:6px 12px;background:var(--card-background-color);color:var(--primary-text-color);box-shadow:0 0 0 1px var(--divider-color) inset}
      button.ok{background:var(--primary-color);color:var(--text-primary-color,#fff);box-shadow:none}
      button.x{background:transparent;box-shadow:none}
      button.wide{width:100%;padding:10px}
      input.num{width:64px;padding:6px;border-radius:8px;border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);text-align:center;font:inherit}
      button.klapp{display:flex;width:100%;gap:8px;text-align:left;padding:10px 12px;background:var(--secondary-background-color);box-shadow:none}
      .log{margin-top:8px}
      .log td{vertical-align:top}
      .log .uhr{white-space:nowrap}
      .log .tag td{background:var(--secondary-background-color)}
      .check{display:flex;align-items:center;gap:6px;cursor:pointer}
      .srow{flex-direction:column;align-items:stretch;gap:4px}
      .stop{display:flex;align-items:center;gap:6px}
      .sval{font-size:1.25em;font-weight:600;font-variant-numeric:tabular-nums}
      .sbot{display:flex;align-items:center;gap:8px}
      button.sm{padding:4px 10px;min-width:34px}
      input.slider{flex:1;min-width:0;height:28px;margin:0;background:transparent;-webkit-appearance:none;appearance:none;cursor:pointer;touch-action:pan-y}
      input.slider::-webkit-slider-runnable-track{height:8px;border-radius:4px;background:linear-gradient(to right,var(--primary-color) var(--pct,0%),var(--divider-color) var(--pct,0%))}
      input.slider::-moz-range-track{height:8px;border-radius:4px;background:var(--divider-color)}
      input.slider::-moz-range-progress{height:8px;border-radius:4px;background:var(--primary-color)}
      input.slider::-webkit-slider-thumb{-webkit-appearance:none;width:22px;height:22px;margin-top:-7px;border-radius:50%;background:var(--primary-color);border:2px solid var(--card-background-color);box-shadow:0 1px 3px rgba(0,0,0,.4)}
      input.slider::-moz-range-thumb{width:20px;height:20px;border-radius:50%;background:var(--primary-color);border:2px solid var(--card-background-color)}
      input.mail{padding:8px;border-radius:8px;border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);font:inherit}
    </style>`;
  }
}

const MM_CARDS = [
  {
    type: "medikamentenplaner-card",
    cls: MedikamentenplanerCard,
    name: "Medikamentenplaner",
    description: "Alles in einer Karte – Ansichten frei wählbar",
  },
  ...[
    ["plan", "Medikamentenplaner – Medikamentenplan", "Tabelle aller Medikamente, Feld antippen zum Abhaken"],
    ["einnahme", "Medikamentenplaner – Offene Einnahmen", "Nur fällige Dosen mit großen Knöpfen (z. B. fürs Küchen-Tablet)"],
    ["verlauf", "Medikamentenplaner – Wann genommen?", "Aufklappbares Einnahme-Protokoll mit Uhrzeit und „Bestätigt über“"],
    ["bestand", "Medikamentenplaner – Bestand & Reichweite", "Bestand, Tagesmenge, Reichweite und Leer-Datum"],
    ["auffuellen", "Medikamentenplaner – Medikamente auffüllen", "Bestand korrigieren und Packungen hinzufügen"],
    ["email", "Medikamentenplaner – Plan per E-Mail", "Medikationsplan als PDF versenden"],
  ].map(([view, name, description]) => ({
    type: `medikamentenplaner-${view}-card`,
    cls: class extends MedikamentenplanerCard {
      static get fixedView() {
        return view;
      }
    },
    name,
    description,
  })),
];

window.customCards = window.customCards || [];
for (const c of MM_CARDS) {
  if (customElements.get(c.type)) continue;
  customElements.define(c.type, c.cls);
  window.customCards.push({ type: c.type, name: c.name, description: c.description, preview: false });
}
