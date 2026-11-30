// Web-App: verbindet Ablage (Projektordner), Statuslogik und Viewer mit der Oberfläche.
import { Ablage, HttpZugang, OrdnerZugang } from "./ablage.js";
import { BLOCKIERT, FREIGABE, INFO as INFO_STUFE, OFFEN, PFLICHT, Projekt, berechne, innerhalbToleranz } from "./kern.js";
import { Viewer, klassenName, NAVIGATION, NAV_STANDARD } from "./viewer.js";
import { THREE } from "./bibliotheken.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const NACHLADEN_MS = 5000;

const app = {
  ablage: null, projekt: null, zustand: null, viewer: null, absender: null,
  auswahl: null, geladeneModelle: new Map(), sichtbareModelle: new Set(),
  mehrfach: new Set(),   // Sammelauswahl (Strg-Klick)
};
window.__dbk = app; // zur Fehlersuche in der Browser-Konsole

// ---------------------------------------------------------------- Einstellungen (nur lokal)

function lokal(name, wert) {
  try {
    if (wert === undefined) return JSON.parse(localStorage.getItem("dbk-" + name) || "null");
    localStorage.setItem("dbk-" + name, JSON.stringify(wert));
  } catch { return null; }
  return wert;
}

// ---------------------------------------------------------------- Start

async function start() {
  zeigeHinweis("Projekt wird geladen …");
  const zugang = (await HttpZugang.verfuegbar()) ? new HttpZugang() : await ordnerWaehlen();
  app.ablage = new Ablage(zugang);
  app.projekt = new Projekt(await app.ablage.ladeProjekt());
  $("projektname").textContent = app.projekt.name || zugang.name;
  document.title = (app.projekt.name || "Projekt") + " – Durchbruchskoordinierung";
  await app.ablage.ladeNeue();
  app.zustand = berechne(app.ablage.alle(), app.projekt);

  app.absender = lokal("absender");
  if (!app.absender || !app.projekt.rollen.some((r) => r.id === app.absender.rolle)) app.absender = await startDialog();
  zeigeBenutzer();

  app.viewer = new Viewer($("viewer"));
  app.viewer.versatz = app.projekt.viewer.versatz_mm || [0, 0, 0];
  await app.viewer.init();
  app.viewer.onAuswahl = (id, strg) => {
    if (strg && id) return mehrfachUmschalten(id);
    if (app.mehrfach.size) { app.mehrfach.clear(); mehrfachZeigen(); }
    waehle(id, false);
  };
  app.viewer.onBauteil = (a) => {
    app.bauteil = a;
    if (a) {
      app.auswahl = null;
      app.viewer.waehle(null);
      document.querySelectorAll(".eintrag.aktiv").forEach((el) => el.classList.remove("aktiv"));
    }
    detailZeichnen();
  };
  app.viewer.onWerkzeugEnde = () => hinweisModus();
  app.viewer.onEbeneErstellt = (e) => {
    if (!e) return;
    app.viewer.schnittboxAus();
    schnittNeu("ebene", { ebene: e }, false);
    zeigeHinweis("Schnitt angelegt – links unter „Schnitte“ umbenennen, umschalten oder umdrehen.");
  };
  {
    const e = ansichtEinstellungen();
    app.viewer.navigation(e.nav);
    app.viewer.boxRahmen = e.boxRahmen;
    app.viewer.beschriftung = e.beschriftung || "auto";
    app.viewer.schnittGriffeZeigen(e.griffe);
  }
  bedienelemente();
  await modelleLaden();
  allesZeichnen();
  zeigeHinweis("");
  setInterval(nachladen, NACHLADEN_MS);
  $("abgleich").onclick = abgleichDialog;
  abgleichZeigen();
}

function ordnerWaehlen() {
  return new Promise((fertig) => {
    if (!OrdnerZugang.unterstuetzt()) {
      dialog(`<h2>Browser nicht unterstützt</h2><p>Bitte Chrome oder Edge verwenden – nur diese können einen Projektordner direkt öffnen.</p>`);
      return;
    }
    const d = dialog(`<h2>Projektordner öffnen</h2>
      <p>Wählen Sie den gemeinsamen Ordner der Durchbruchskoordinierung (der Ordner mit <code>projekt.json</code>).</p>
      <div class="reihe"><button id="ordner-knopf">Ordner wählen</button></div>
      <div id="ordner-fehler" class="fehlermeldung"></div>`);
    d.querySelector("#ordner-knopf").onclick = async () => {
      try {
        const z = await OrdnerZugang.waehlen();
        await z.lies("projekt.json");
        schliesseDialog();
        fertig(z);
      } catch (e) {
        d.querySelector("#ordner-fehler").textContent = e.name === "NotFoundError"
          ? "In diesem Ordner liegt keine projekt.json." : (e.name === "AbortError" ? "" : e.message);
      }
    };
  });
}

function startDialog() {
  return new Promise((fertig) => {
    const a = app.absender || {};
    const firmen = [...new Set(app.ablage.alle().map((e) => e.firma))].sort();
    const d = dialog(`<h2>Wer arbeitet?</h2>
      <label>Name<input id="d-name" value="${esc(a.name)}" placeholder="Vorname Nachname" autocomplete="name"></label>
      <label>Firma<input id="d-firma" value="${esc(a.firma)}" list="d-firmen" placeholder="Firma">
        <datalist id="d-firmen">${firmen.map((f) => `<option value="${esc(f)}">`).join("")}</datalist></label>
      <label>Rolle<select id="d-rolle">${app.projekt.rollen.map((r) =>
        `<option value="${esc(r.id)}" ${r.id === a.rolle ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select></label>
      <div id="d-fehler" class="fehlermeldung"></div>
      <div class="reihe"><button id="d-ok">Starten</button></div>`);
    const ok = () => {
      const w = { name: d.querySelector("#d-name").value.trim(), firma: d.querySelector("#d-firma").value.trim(), rolle: d.querySelector("#d-rolle").value };
      if (!w.name || !w.firma) { d.querySelector("#d-fehler").textContent = "Bitte Name und Firma eintragen."; return; }
      lokal("absender", w);
      schliesseDialog();
      fertig(w);
    };
    d.querySelector("#d-ok").onclick = ok;
    d.addEventListener("keydown", (e) => { if (e.key === "Enter") ok(); });
    d.querySelector("#d-name").focus();
  });
}

function dialog(html) {
  const h = $("dialog");
  h.innerHTML = `<div class="dialog">${html}</div>`;
  h.hidden = false;
  return h.firstElementChild;
}
function schliesseDialog() { $("dialog").hidden = true; $("dialog").innerHTML = ""; }

function zeigeBenutzer() {
  const a = app.absender;
  $("benutzer").textContent = `${a.name} · ${app.projekt.rollenName(a.rolle)}`;
  $("benutzer").title = `${a.firma} – klicken zum Ändern`;
}

function zeigeHinweis(text) { $("hinweis").textContent = text; }

// ---------------------------------------------------------------- Modelle

async function modelleLaden() {
  const ebenen = [];
  const ansicht = ansichtEinstellungen();
  for (const [id, m] of Object.entries(app.zustand.modelle)) {
    const v = m.aktuell;
    if (v.ebenen && (!ebenen.length || id === "ARC")) ebenen.splice(0, ebenen.length, ...v.ebenen);
    if (ansicht.nichtLaden.includes(id)) continue;          // „nur bei mir nicht laden“
    if (app.geladeneModelle.get(id) === v.hash) continue;
    zeigeHinweis(`Modell ${id} wird geladen …`);
    try {
      if (/\.ifc$/i.test(v.datei)) await ifcLaden(id, v);
      else if (/\.png$/i.test(v.datei) && v.plan) {
        await app.viewer.ladePlan(id, await app.ablage.liesBinaer(v.datei), v.plan);
        app.geladeneModelle.set(id, v.hash);
        continue;                                  // Pläne: anfangs ausgeblendet, eigene Liste
      } else if (/\.fbx$/i.test(v.datei)) {
        const info = v.info ? JSON.parse(new TextDecoder("utf-8").decode(await app.ablage.liesBinaer(v.info))) : null;
        await fbxLaden(id, v, info);
      } else await app.viewer.ladeModell(id, await app.ablage.liesBinaer(v.datei));
      app.geladeneModelle.set(id, v.hash);
      app.sichtbareModelle.add(id);
      const a = ausrichtungVon(id);
      if (a) app.viewer.ausrichten(id, a);
    } catch (e) {
      console.error(e);
      zeigeHinweis(`Modell ${id} konnte nicht geladen werden: ${e.message}`);
    }
  }
  if (!app.ersteAnsicht && app.geladeneModelle.size) { app.ersteAnsicht = true; await app.viewer.allesZeigen(); }
  if (!ebenen.length && app.viewer.ifcEbenen?.size) {
    for (const [name, hoehe_mm] of app.viewer.ifcEbenen) ebenen.push({ name, hoehe_mm });
  }
  app.viewer.setzeEbenen(ebenen);
  const g = $("geschoss"), vorher = g.value;
  g.innerHTML = `<option value="">Alle Geschosse</option>` +
    [...app.viewer.ebenen].reverse().map((e) => `<option>${esc(e.name)}</option>`).join("");
  g.value = vorher;
  ebenenSchalter();
  if (ansichtEinstellungen().roentgen) await app.viewer.roentgen(true);
  inhalteZeichnen();
  zeigeHinweis(app.geladeneModelle.size ? "" :
    "Noch kein Modell. Links „+ Modell laden“ (IFC/FBX) oder in Revit: Durchbruchskoordination › Ansichten.");
}

/** „Decke 335 × 270 mm, Tiefe 300 · UK −0,18 m · OK +0,12 m“ – aus den Objektdaten. */
function masseText(od) {
  const m = od.geometrie?.masse || {}, mm = (v) => Math.round(v).toLocaleString("de-DE");
  const meter = (v) => (v >= 0 ? "+" : "−") + (Math.abs(v) / 1000).toFixed(2).replace(".", ",") + " m";
  let teil;
  if (m.durchmesser) teil = `Ø ${mm(m.durchmesser)} mm`;
  else if (m.laenge) teil = `B × L ${mm(m.breite)} × ${mm(m.laenge)} mm`;
  else if (m.breite) teil = `B × H ${mm(m.breite)} × ${mm(m.hoehe)} mm`;
  else teil = od.groesse || "";
  const art = od.lage === "decke" ? "Decke" : od.lage === "wand" ? "Wand" : "";
  return [[art, teil].filter(Boolean).join(" "), m.tiefe ? `Tiefe ${mm(m.tiefe)}` : "",
    od.uk_mm != null ? "UK " + meter(od.uk_mm) : "", od.ok_mm != null ? "OK " + meter(od.ok_mm) : ""].filter(Boolean).join(" · ");
}

/** Geladene Modelle, die es laut Zustand nicht mehr gibt (entfernt), aus der Szene nehmen. */
async function modelleAbgleichen() {
  for (const id of [...app.geladeneModelle.keys()]) {
    if (app.zustand.modelle[id]) continue;
    await app.viewer.entferneModell(id);
    app.geladeneModelle.delete(id);
    app.sichtbareModelle.delete(id);
  }
  inhalteZeichnen();
}

/** FBX: vorhandene kompakte Fassung (.dbkg) nutzen, sonst FBX lesen und die kompakte Fassung für alle ablegen. */
async function fbxLaden(id, v, info) {
  const kompakt = v.datei.replace(/\.fbx$/i, ".dbkg");
  try {
    await app.viewer.ladeFbxKompakt(id, await app.ablage.liesBinaer(kompakt), info);
    return;
  } catch { /* noch nicht umgewandelt */ }
  zeigeHinweis(`Modell ${id}: FBX wird gelesen und einmalig kompakt abgelegt …`);
  await app.viewer.ladeFbx(id, await app.ablage.liesBinaer(v.datei), info);
  try {
    const daten = await app.viewer.fbxKompakt(id);
    if (daten) await app.ablage.zugang.schreibe(kompakt, daten);
  } catch (e) {
    console.warn("Kompakte Fassung konnte nicht abgelegt werden (evtl. schon vorhanden):", e.message);
  }
}

/** IFC: vorhandene Fragments nutzen, sonst einmal umwandeln und für alle ablegen. */
async function ifcLaden(id, v) {
  const frag = v.datei.replace(/\.ifc$/i, ".frag");
  try {
    await app.viewer.ladeModell(id, await app.ablage.liesBinaer(frag));
    return;
  } catch { /* noch nicht umgewandelt */ }
  zeigeHinweis(`Modell ${id}: IFC wird in Fragments umgewandelt (einmalig) …`);
  const puffer = await app.viewer.ladeIfc(id, await app.ablage.liesBinaer(v.datei),
    (p) => zeigeHinweis(`Modell ${id}: Umwandlung ${Math.round((p.progress ?? p) * 100) || ""} % …`));
  try {
    await app.ablage.zugang.schreibe(frag, puffer);
  } catch (e) {
    console.warn("Fragments konnten nicht abgelegt werden (evtl. schon vorhanden):", e.message);
  }
}

/** IFC/FBX-Datei hochladen: ablegen unter modelle/<Kürzel>/<Hash>.<format> und veröffentlichen. */
function modellDialog(datei) {
  const vorschlag = { ARC: "Architektur", TWP: "Tragwerk", HLS: "TGA HLS", ELT: "Elektro", LAB: "Labor" };
  const format = /\.fbx$/i.test(datei.name) ? "fbx" : "ifc";
  const d = dialog(`<h2>Modell laden</h2>
    <p style="margin:0;color:var(--text-2)"><b>${esc(datei.name)}</b> (${Math.round(datei.size / 1e5) / 10} MB) –
      ${format === "ifc" ? "wird einmalig in Fragments umgewandelt und liegt" : "liegt"} danach für alle im Projektordner.
      Passt die Lage nicht, links am Modell auf ⌖ klicken und ausrichten.</p>
    <label>Name im Viewer<input id="m-name" value="${esc(datei.name.replace(/\.(ifc|fbx)$/i, ""))}"></label>
    <label>Kürzel<input id="m-kuerzel" list="m-kuerzel-liste" value="ARC" title="Eindeutige Kennung des Modells – gleiches Kürzel = neue Version">
      <datalist id="m-kuerzel-liste">${Object.entries(vorschlag).map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</datalist></label>
    <div id="m-fehler" class="fehlermeldung"></div>
    <div class="reihe"><button id="m-abbrechen">Abbrechen</button><button id="m-ok">Hochladen</button></div>`);
  d.querySelector("#m-abbrechen").onclick = schliesseDialog;
  d.querySelector("#m-ok").onclick = async () => {
    const kuerzel = d.querySelector("#m-kuerzel").value.trim().toUpperCase().replace(/[^A-Z0-9_-]/g, "");
    const name = d.querySelector("#m-name").value.trim();
    const fehler = (t) => { d.querySelector("#m-fehler").textContent = t; };
    if (!kuerzel) return fehler("Bitte ein Kürzel angeben, z. B. ARC.");
    const besitzer = app.zustand.modelle[kuerzel]?.besitzer;
    if (besitzer && besitzer !== app.absender.firma) return fehler(`Das Modell ${kuerzel} gehört ${besitzer}. Bitte ein anderes Kürzel wählen.`);
    d.querySelector("#m-ok").disabled = true;
    try {
      fehler("Datei wird gelesen …");
      const daten = await datei.arrayBuffer();
      const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-1", daten))]
        .map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
      const pfad = `modelle/${kuerzel}/${hash}.${format}`;
      fehler("Datei wird in den Projektordner kopiert …");
      try { await app.ablage.zugang.schreibe(pfad, daten); } catch (e) { if (!/existiert|409/.test(e.message)) throw e; }
      await app.ablage.schreibe(app.absender, "modell_veroeffentlicht", null, {
        modell: kuerzel, datei: pfad, hash, format, quelle: datei.name, ...(name ? { name } : {}),
        stand: new Date().toLocaleString("de-DE"), groesse_mb: Math.round(daten.byteLength / 1e4) / 100,
      });
      schliesseDialog();
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      await modelleLaden();
      allesZeichnen();
    } catch (e) {
      console.error(e);
      fehler("Hochladen fehlgeschlagen: " + e.message);
      d.querySelector("#m-ok").disabled = false;
    }
  };
}

// ---------------------------------------------------------------- Durchbrüche aus IFC (Prüfrunde)

/** IFC: erst fragen, ob Modell oder Durchbrüche. FBX ist immer ein Modell. */
function hochladeWahl(datei) {
  if (!/\.ifc$/i.test(datei.name)) return modellDialog(datei);
  const d = dialog(`<h2>IFC hochladen</h2>
    <p class="p-klein"><b>${esc(datei.name)}</b> (${Math.round(datei.size / 1e5) / 10} MB) – was soll damit passieren?</p>
    <div class="wahl">
      <button id="w-modell"><b>Modell hochladen</b><span>zum Anschauen und Koordinieren – Architektur, Tragwerk, TGA …</span></button>
      <button id="w-durch"><b>Durchbrüche hochladen (Prüfrunde)</b><span>Öffnungen und „Provision for Void“ aus der Datei werden als neue Runde zur Prüfung eingereicht</span></button>
    </div>
    <div class="reihe"><button id="w-abbrechen">Abbrechen</button></div>`);
  d.querySelector("#w-abbrechen").onclick = schliesseDialog;
  d.querySelector("#w-modell").onclick = () => modellDialog(datei);
  d.querySelector("#w-durch").onclick = () => durchbruchDialog(datei);
}

/** Bisheriges Kürzel der eigenen Firma (Teil vor „:“ in den Objekt-IDs). */
function eigenesKuerzel() {
  const zaehler = new Map();
  for (const o of app.zustand.objekte.values()) {
    if (o.besitzer !== app.absender.firma) continue;
    const k = o.id.split(":")[0];
    zaehler.set(k, (zaehler.get(k) || 0) + 1);
  }
  return [...zaehler].sort((a, b) => b[1] - a[1])[0]?.[0]
    || app.absender.firma.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6) || "IFC";
}

/** festerStand: Prüflauf, in den die Datei geht (aus dem Block heraus); sonst frei wählbar. */
async function durchbruchDialog(datei, festerStand = null) {
  const d = dialog(`<h2>Durchbrüche aus IFC</h2><p id="db-lauf" class="p-klein">Datei wird gelesen …</p>`);
  let gelesen;
  try {
    const { durchbruecheLesen, objektdaten } = await import("./ifc_durchbrueche.js");
    gelesen = await durchbruecheLesen(await datei.arrayBuffer(), (t) => { d.querySelector("#db-lauf").textContent = t; });
    d.querySelector("#db-lauf").textContent = "Maße werden bestimmt …";
    for (const k of gelesen.kandidaten) k.daten = await objektdaten(k, "", datei.name);
  } catch (e) {
    console.error(e);
    d.innerHTML = `<h2>Durchbrüche aus IFC</h2><div class="fehlermeldung">Die Datei ließ sich nicht lesen: ${esc(e.message)}</div>
      <div class="reihe"><button id="db-zu">Schließen</button></div>`;
    d.querySelector("#db-zu").onclick = schliesseDialog;
    return;
  }
  const { gruppen, kandidaten } = gelesen;
  if (!kandidaten.length) {
    d.innerHTML = `<h2>Durchbrüche aus IFC</h2>
      <p>In <b>${esc(datei.name)}</b> gibt es keine Öffnungen (IfcOpeningElement ohne Tür/Fenster) und keine Platzhalter
      (IfcBuildingElementProxy).${gelesen.ohneGeometrie ? ` ${gelesen.ohneGeometrie} Element(e) ohne Geometrie übersprungen.` : ""}</p>
      <div class="reihe"><button id="db-zu">Schließen</button></div>`;
    d.querySelector("#db-zu").onclick = schliesseDialog;
    return;
  }
  const firma = app.absender.firma;
  const meineStaende = [...new Set([...app.zustand.objekte.values()].filter((o) => o.besitzer === firma && o.stand).map((o) => o.stand))];
  const rundenname = `Runde ${Object.keys(app.zustand.runden).length + 1}`;
  d.innerHTML = `<h2>Durchbrüche aus IFC</h2>
    <p class="p-klein"><b>${esc(datei.name)}</b>: ${kandidaten.length} mögliche Durchbrüche. Welche Gruppen sind Durchbrüche?
      Vorausgewählt sind Öffnungen und Elemente mit „Provision for Void“ oder passendem Namen.</p>
    <div class="db-gruppen">${gruppen.map((g, i) => `<label class="haken"><input type="checkbox" data-g="${i}" ${g.vorgewaehlt ? "checked" : ""}>
      <span>${esc(g.schluessel)}</span><span class="zahl">${g.anzahl}</span></label>`).join("")}</div>
    <label>Kürzel (Anfang der Durchbruch-IDs, gleich lassen für Folgerunden)<input id="db-kuerzel" value="${esc(eigenesKuerzel())}"></label>
    ${festerStand !== null
      ? `<label>Prüflauf<input id="db-stand" value="${esc(festerStand)}" readonly title="Neue Runde in diesem Prüflauf"></label>`
      : `<label>Prüflauf – gleicher Name ersetzt den bisherigen Stand<input id="db-stand" list="db-staende" value="${esc(datei.name.replace(/\.ifc$/i, ""))}">
      <datalist id="db-staende">${meineStaende.map((s) => `<option value="${esc(s)}">`).join("")}</datalist></label>`}
    <div class="zwei"><label>Name der Runde<input id="db-runde" value="${esc(rundenname)}"></label>
      <label>Frist (optional)<input id="db-frist" type="date"></label></div>
    <label class="haken"><input type="checkbox" id="db-modell"> Datei zusätzlich als Modell zeigen</label>
    <div id="db-vorschau" class="db-vorschau"></div>
    <div id="db-fehler" class="fehlermeldung"></div>
    <div class="reihe"><button id="db-abbrechen">Abbrechen</button><button id="db-ok">Einreichen</button></div>`;
  const wert = (id) => d.querySelector(id).value.trim();
  const auswahl = () => {
    const an = new Set([...d.querySelectorAll("[data-g]")].filter((c) => c.checked).map((c) => gruppen[+c.dataset.g].schluessel));
    const kuerzel = wert("#db-kuerzel").toUpperCase().replace(/[^A-Z0-9_-]/g, "");
    const stand = wert("#db-stand");
    const objekte = {}, art = { neu: 0, geaendert: 0, unveraendert: 0, fremd: 0 };
    for (const k of kandidaten.filter((k) => an.has(k.schluessel))) {
      const oid = `${kuerzel}:${k.guid}`;
      const o = app.zustand.objekte.get(oid);
      const daten = { ...k.daten, modell: kuerzel, nummer: o?.daten?.nummer || k.daten.nummer };
      if (o && o.besitzer !== firma) { art.fremd++; continue; }
      objekte[oid] = daten;
      if (!o || !o.daten || o.geloescht) art.neu++;
      else if (o.geometrieHash === daten.geometrie_hash || innerhalbToleranz(o.daten, daten, app.projekt.toleranzMm)) art.unveraendert++;
      else art.geaendert++;
    }
    const entfallen = [...app.zustand.objekte.values()].filter((o) => o.besitzer === firma && (o.stand || "") === stand
      && !o.geloescht && !o.entfaellt && !(o.id in objekte)).length;
    return { kuerzel, stand, objekte, art, entfallen };
  };
  const vorschau = () => {
    const a = auswahl();
    d.querySelector("#db-vorschau").innerHTML = `${Object.keys(a.objekte).length} Durchbrüche: <b>${a.art.neu}</b> neu,
      <b>${a.art.geaendert}</b> geändert, ${a.art.unveraendert} unverändert (Toleranz ${app.projekt.toleranzMm} mm)` +
      (a.entfallen ? `, <b>${a.entfallen}</b> entfallen aus dem Stand „${esc(a.stand)}“` : "") +
      (a.art.fremd ? `<br>${a.art.fremd} gehören einer anderen Firma und werden übersprungen.` : "");
  };
  d.querySelectorAll("[data-g], #db-kuerzel, #db-stand").forEach((el) => { el.oninput = vorschau; el.onchange = vorschau; });
  vorschau();
  d.querySelector("#db-abbrechen").onclick = schliesseDialog;
  d.querySelector("#db-ok").onclick = async () => {
    const fehler = (t) => { d.querySelector("#db-fehler").textContent = t; };
    const a = auswahl();
    if (!a.kuerzel) return fehler("Bitte ein Kürzel angeben.");
    if (!a.stand) return fehler("Bitte einen Namen für den Stand angeben.");
    if (!Object.keys(a.objekte).length && !confirm(`Keine Durchbrüche gewählt – den Stand „${a.stand}“ leer einreichen?`)) return;
    d.querySelector("#db-ok").disabled = true;
    try {
      const runde = "R-" + new Date().toISOString().replace(/[-:.]/g, "").slice(0, 15);
      await app.ablage.schreibe(app.absender, "pruefrunde_gestartet", null, {
        runde, name: wert("#db-runde") || `Runde ${Object.keys(app.zustand.runden).length + 1}`,
        frist: wert("#db-frist") || null, stand: a.stand });
      await app.ablage.schreibe(app.absender, "stand_eingereicht", null, {
        stand: a.stand, runde, mitglieder: Object.keys(a.objekte).sort(), objekte: a.objekte });
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      allesZeichnen();
      zeigeHinweis(`${wert("#db-runde")}: ${Object.keys(a.objekte).length} Durchbrüche aus ${datei.name} eingereicht ` +
        `(${a.art.neu} neu, ${a.art.geaendert} geändert${a.entfallen ? `, ${a.entfallen} entfallen` : ""}).`);
      if (d.querySelector("#db-modell").checked) modellDialog(datei);
      else schliesseDialog();
    } catch (e) {
      console.error(e);
      fehler("Einreichen fehlgeschlagen: " + e.message);
      d.querySelector("#db-ok").disabled = false;
    }
  };
}

// ---------------------------------------------------------------- Projekt-Einstellungen

const STUFEN = [["pflicht", "Pflicht"], ["info", "Info"], ["", "nicht beteiligt"]];
const WIRKUNG_NAMEN = [["offen", "offen (bleibt in Prüfung)"], ["blockiert", "blockiert (wie abgelehnt)"], ["freigabe", "Freigabe"]];

/**
 * Rollen und Prüfpflicht, eigene Status, Toleranz und Name – gespeichert in projekt.json.
 * Ändern darf nur die Firma, die das Projekt angelegt hat (ältere Projekte ohne Eintrag: wer zuerst speichert).
 */
async function projektEinstellungen() {
  const roh = await app.ablage.ladeProjekt();
  const p = new Projekt(roh);
  const darf = !p.angelegtVon || p.angelegtVon === app.absender.firma;
  const pflicht = Object.keys(p.pflicht).length ? { ...p.pflicht }
    : Object.fromEntries(p.rollen.map((r) => [r.id, p.beteiligung({})[r.id] || ""]));
  let rollen = p.rollen.map((r) => ({ ...r, stufe: pflicht[r.id] || "" }));
  let status = p.status.filter((s) => !["freigegeben", "abgelehnt"].includes(s.id)).map((s) => ({ ...s }));
  const sperre = darf ? "" : "disabled";

  const zeichnen = () => {
    const d = dialog(`<h2>Projekt-Einstellungen</h2>
      ${darf ? "" : `<p class="p-klein">Ändern kann nur ${esc(p.angelegtVon)} (hat das Projekt angelegt). Sie sehen die Einstellungen.</p>`}
      <label>Projektname<input id="pe-name" value="${esc(p.name)}" ${sperre}></label>
      <label>Toleranz für „unverändert“ (mm je Richtung und Maß)<input id="pe-tol" type="number" min="0" step="1" value="${p.toleranzMm}" ${sperre}></label>
      <div class="p-abschnitt">Rollen und Prüfpflicht – gilt für alle Durchbrüche</div>
      <div class="pe-tabelle">${rollen.map((r, i) => `
        <input data-r-id="${i}" value="${esc(r.id)}" title="Kürzel" ${sperre}>
        <input data-r-name="${i}" value="${esc(r.name)}" title="Name" ${sperre}>
        <select data-r-stufe="${i}" ${sperre}>${STUFEN.map(([k, n]) => `<option value="${k}" ${r.stufe === k ? "selected" : ""}>${n}</option>`).join("")}</select>
        <button data-r-weg="${i}" title="Rolle entfernen" ${sperre}>✕</button>`).join("")}</div>
      ${darf ? `<button id="pe-rolle">+ Rolle</button>` : ""}
      <div class="p-abschnitt">Weitere Status (neben Freigegeben und Abgelehnt)</div>
      <div class="pe-tabelle pe-status">${status.map((s, i) => `
        <input data-s-name="${i}" value="${esc(s.name)}" ${sperre}>
        <select data-s-wirkung="${i}" ${sperre}>${WIRKUNG_NAMEN.map(([k, n]) => `<option value="${k}" ${s.wirkung === k ? "selected" : ""}>${n}</option>`).join("")}</select>
        <button data-s-weg="${i}" title="Status entfernen" ${sperre}>✕</button>`).join("")}</div>
      ${darf ? `<button id="pe-status">+ Status</button>` : ""}
      <p id="pe-fehler" class="fehler"></p>
      <div class="reihe" style="justify-content:flex-end; margin-top:12px">
        <button id="pe-zu">${darf ? "Abbrechen" : "Schließen"}</button>
        ${darf ? `<button id="pe-ok" class="haupt">Speichern</button>` : ""}</div>`);
    const lesen = () => {
      rollen = rollen.map((r, i) => ({ id: d.querySelector(`[data-r-id="${i}"]`).value.trim().toUpperCase(),
        name: d.querySelector(`[data-r-name="${i}"]`).value.trim(), stufe: d.querySelector(`[data-r-stufe="${i}"]`).value }));
      status = status.map((s, i) => ({ ...s, name: d.querySelector(`[data-s-name="${i}"]`).value.trim(),
        wirkung: d.querySelector(`[data-s-wirkung="${i}"]`).value }));
      p.name = d.querySelector("#pe-name").value.trim();
      p.toleranzMm = Math.max(0, parseFloat(d.querySelector("#pe-tol").value) || 0);
    };
    d.querySelector("#pe-zu").onclick = schliesseDialog;
    if (!darf) return;
    d.querySelector("#pe-rolle").onclick = () => { lesen(); rollen.push({ id: "", name: "", stufe: "info" }); zeichnen(); };
    d.querySelector("#pe-status").onclick = () => { lesen(); status.push({ id: "", name: "", wirkung: "offen", farbe: "#854F0B" }); zeichnen(); };
    d.querySelectorAll("[data-r-weg]").forEach((b) => b.onclick = () => { lesen(); rollen.splice(+b.dataset.rWeg, 1); zeichnen(); });
    d.querySelectorAll("[data-s-weg]").forEach((b) => b.onclick = () => { lesen(); status.splice(+b.dataset.sWeg, 1); zeichnen(); });
    d.querySelector("#pe-ok").onclick = async () => {
      lesen();
      const fehler = (t) => { d.querySelector("#pe-fehler").textContent = t; };
      if (!p.name) return fehler("Bitte einen Projektnamen angeben.");
      if (rollen.some((r) => !r.id || !r.name)) return fehler("Jede Rolle braucht Kürzel und Name.");
      if (new Set(rollen.map((r) => r.id)).size !== rollen.length) return fehler("Rollen-Kürzel doppelt.");
      if (!rollen.some((r) => r.stufe === "pflicht")) return fehler("Mindestens eine Rolle muss Pflicht sein.");
      if (status.some((s) => !s.name)) return fehler("Jeder Status braucht einen Namen.");
      const neu = { ...roh, name: p.name, toleranz_mm: p.toleranzMm, angelegt_von: p.angelegtVon || app.absender.firma,
        rollen: rollen.map(({ id, name }) => ({ id, name })),
        pflicht: Object.fromEntries(rollen.filter((r) => r.stufe).map((r) => [r.id, r.stufe])),
        status: status.map((s) => ({ ...s, id: s.id || s.name.toLowerCase().replace(/[^a-z0-9äöüß]+/g, "_") })) };
      try {
        await app.ablage.zugang.ueberschreibe("projekt.json", JSON.stringify(neu, null, 2));
        app.projekt = new Projekt(neu);
        app.zustand = berechne(app.ablage.alle(), app.projekt);
        schliesseDialog();
        $("projektname").textContent = app.projekt.name;
        allesZeichnen();
        zeigeHinweis("Projekt-Einstellungen gespeichert – gelten für alle Beteiligten.");
      } catch (e) { fehler("Speichern fehlgeschlagen: " + e.message); }
    };
  };
  zeichnen();
}

// ---------------------------------------------------------------- Schnitte: benannt, Liste, umschalten

/**
 * Gespeicherte Schnitte (in diesem Browser, je Projekt): {id, name, art: "box"|"ebene", box: {min, max}, ebene: {normal, punkt}}.
 * Immer höchstens einer ist aktiv – Umschalten in der Liste links oder oben im Auswahlfeld.
 */
function schnittDaten(neu) {
  const schluessel = "schnitte-" + (app.projekt.name || "projekt");
  const d = lokal(schluessel) || { liste: [], aktiv: null };
  if (neu) { Object.assign(d, neu); lokal(schluessel, d); }
  return d;
}

function schnittAktiv() {
  const d = schnittDaten();
  return d.liste.find((s) => s.id === d.aktiv) || null;
}

/** Änderungen am aktiven Schnitt (Pfeil gezogen, Regler) in die Liste übernehmen. */
function schnittMerken() {
  const d = schnittDaten(), s = d.liste.find((x) => x.id === d.aktiv), v = app.viewer;
  if (!s) return;
  if (s.art === "box" && v.box.an) s.box = { min: v.box.min.toArray(), max: v.box.max.toArray() };
  if (s.art === "ebene") { const e = v.ebeneLesen(); if (e) s.ebene = e; }
  schnittDaten(d);
}

function schnittAktivieren(id) {
  schnittMerken();
  app.auswahlBox = false;
  const d = schnittDaten(), s = d.liste.find((x) => x.id === id) || null, v = app.viewer;
  v.ebeneSetzen(s?.art === "ebene" ? s.ebene : null);
  if (s?.art === "box") v.schnittboxSetzen(new THREE.Vector3(...s.box.min), new THREE.Vector3(...s.box.max));
  else v.schnittboxAus();
  schnittDaten({ aktiv: s ? s.id : null });
  schnitteZeichnen();
}

function schnittNeu(art, werte, merken = true) {
  if (merken) schnittMerken();
  const d = schnittDaten();
  const nr = d.liste.filter((s) => s.art === art).length + 1;
  const s = { id: Math.random().toString(36).slice(2, 10), name: (art === "box" ? "Box " : "Schnitt ") + nr, art, ...werte };
  d.liste.push(s);
  d.aktiv = s.id;
  schnittDaten(d);
  schnitteZeichnen();
  return s;
}

function schnitteZeichnen() {
  const d = schnittDaten(), v = app.viewer, offen = app.offenerSchnitt;
  const wahl = $("schnitt-wahl");
  wahl.innerHTML = `<option value="">Kein Schnitt</option>` +
    d.liste.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
  wahl.value = d.aktiv || "";
  wahl.classList.toggle("an", !!d.aktiv);
  const zeile = (s) => {
    const an = s.id === d.aktiv;
    const art = s.art === "box" ? "Schnittbox" : (Math.abs(s.ebene?.normal?.[1] || 0) > 0.9 ? "Schnitt waagrecht" : "Schnitt senkrecht");
    return `<div class="i-zeile s-zeile ${an ? "s-an" : "aus"}">
      <div class="i-oben">
        <button class="s-punkt ${an ? "an" : ""}" data-s-an="${esc(s.id)}" title="${an ? "Ausschalten" : "Diesen Schnitt zeigen"}"></button>
        <span class="i-name" data-s-name="${esc(s.id)}" title="Doppelklick: umbenennen">${esc(s.name)}</span>
        <button class="i-knopf ${offen === s.id ? "an" : ""}" data-s-mehr="${esc(s.id)}" title="${s.art === "box" ? "Seiten verschieben" : "Umdrehen"}">⌖</button>
        <button class="i-knopf" data-s-weg="${esc(s.id)}" title="Schnitt löschen">✕</button>
      </div>
      <div class="i-klein">${art}</div>
      ${offen === s.id ? schnittMehr(s, an) : ""}
    </div>`;
  };
  $("i-schnitte").innerHTML = (d.liste.length ? d.liste.map(zeile).join("") :
    `<div class="leer">Noch kein Schnitt. „+ Schnitt“ (danach auf eine Fläche klicken) oder „+ Box“.</div>`);
  const liste = $("i-schnitte");
  liste.querySelectorAll("[data-s-an]").forEach((b) => b.onclick = () =>
    schnittAktivieren(b.dataset.sAn === schnittDaten().aktiv ? null : b.dataset.sAn));
  liste.querySelectorAll("[data-s-name]").forEach((el) => el.ondblclick = () => {
    const dd = schnittDaten(), s = dd.liste.find((x) => x.id === el.dataset.sName);
    const name = prompt("Name des Schnitts:", s.name);
    if (name && name.trim()) { s.name = name.trim(); schnittDaten(dd); schnitteZeichnen(); }
  });
  liste.querySelectorAll("[data-s-name]").forEach((el) => el.onclick = () => {
    if (schnittDaten().aktiv !== el.dataset.sName) schnittAktivieren(el.dataset.sName);
  });
  liste.querySelectorAll("[data-s-mehr]").forEach((b) => b.onclick = () => {
    app.offenerSchnitt = app.offenerSchnitt === b.dataset.sMehr ? null : b.dataset.sMehr;
    if (app.offenerSchnitt && schnittDaten().aktiv !== app.offenerSchnitt) schnittAktivieren(app.offenerSchnitt);
    else schnitteZeichnen();
  });
  liste.querySelectorAll("[data-s-weg]").forEach((b) => b.onclick = () => {
    const dd = schnittDaten();
    if (dd.aktiv === b.dataset.sWeg) { v.ebeneSetzen(null); v.schnittboxAus(); dd.aktiv = null; }
    dd.liste = dd.liste.filter((x) => x.id !== b.dataset.sWeg);
    schnittDaten(dd);
    schnitteZeichnen();
  });
  schnittMehrVerbinden(liste);
}

function schnittMehr(s, an) {
  if (s.art === "ebene") {
    return `<div class="i-mehr"><div class="reihe"><button data-s-drehen>Andere Seite wegschneiden</button></div>
      <span class="p-klein">Die Ebene im Bild am Pfeil verschieben – die Lage wird beim Umschalten gemerkt.</span></div>`;
  }
  const g = app.viewer.modellGrenzen(), b = s.box;
  const regler = (k, i, name) => {
    const lo = g.min[k], hi = g.max[k], schritt = Math.max(0.05, (hi - lo) / 400);
    return `<span>${name}</span>
      <input type="range" data-s-achse="${k}" data-s-seite="min" min="${lo}" max="${hi}" step="${schritt}" value="${b.min[i]}">
      <input type="range" data-s-achse="${k}" data-s-seite="max" min="${lo}" max="${hi}" step="${schritt}" value="${b.max[i]}">`;
  };
  return `<div class="i-mehr">
    <div class="s-regler">${regler("x", 0, "Ost–West")}${regler("z", 2, "Nord–Süd")}${regler("y", 1, "Höhe")}</div>
    <div class="reihe"><button data-s-auswahl title="Um den gewählten Durchbruch bzw. das gewählte Bauteil">Um Auswahl</button>
      <button data-s-geschoss title="Höhe auf das oben gewählte Geschoss begrenzen">Auf Geschoss</button></div>
    ${an ? "" : `<span class="p-klein">Zum Verschieben erst einschalten (Punkt links).</span>`}</div>`;
}

function schnittMehrVerbinden(liste) {
  const box = liste.querySelector(".i-mehr");
  if (!box) return;
  const v = app.viewer;
  const drehen = box.querySelector("[data-s-drehen]");
  if (drehen) drehen.onclick = async () => {
    const id = [...v.clipper.list.keys()][0];
    if (id) { await v.schnittUmdrehen(id); schnittMerken(); }
  };
  box.querySelectorAll("input[data-s-achse]").forEach((r) => {
    r.oninput = () => { if (v.box.an) v.schnittboxSeite(r.dataset.sAchse, r.dataset.sSeite, parseFloat(r.value)); };
    r.onchange = () => { schnittMerken(); };
  });
  const auswahl = box.querySelector("[data-s-auswahl]");
  if (auswahl) auswahl.onclick = () => { v.schnittboxUm(app.auswahl); schnittMerken(); schnitteZeichnen(); };
  const geschoss = box.querySelector("[data-s-geschoss]");
  if (geschoss) geschoss.onclick = () => {
    const i = v.ebenen.findIndex((x) => x.name === v.geschoss);
    if (i < 0) { zeigeHinweis("Oben zuerst ein Geschoss wählen."); return; }
    const g = v.modellGrenzen(), lo = v.ebenen[i].y - 0.3, hi = v.ebenen[i + 1] ? v.ebenen[i + 1].y : g.max.y;
    v.schnittboxSetzen(new THREE.Vector3(v.box.min.x, lo, v.box.min.z), new THREE.Vector3(v.box.max.x, hi, v.box.max.z));
    schnittMerken();
    schnitteZeichnen();
  };
}

// ---------------------------------------------------------------- Einstellungsfenster „Ansicht“

function ansichtEinstellungen(neu) {
  const alt = lokal("ansicht") || {};
  const e = { reiter: "navigation", nav: { ...NAV_STANDARD }, nichtLaden: [], boxRahmen: true, griffe: true, ...alt };
  if (neu) { Object.assign(e, neu); lokal("ansicht", e); }
  if (e.reiter === "modelle" || e.reiter === "schnitte") e.reiter = "navigation";   // stehen jetzt in der Seitenleiste
  return e;
}

function ebenenSchalter() { if (!$("panel").hidden) panelZeichnen(); }

function panelUmschalten() {
  const p = $("panel");
  p.hidden = !p.hidden;
  $("einstellungen").classList.toggle("an", !p.hidden);
  if (!p.hidden) panelZeichnen();
}

function panelZeichnen() {
  const e = ansichtEinstellungen();
  const reiter = [["navigation", "Navigation"], ["darstellung", "Darstellung"]];
  const kopf = `<div class="p-kopf">${reiter.map(([k, n]) => `<button data-reiter="${k}" class="${e.reiter === k ? "an" : ""}">${n}</button>`).join("")}
    <button class="p-zu" title="Schließen">✕</button></div>`;
  let inhalt = "";
  const v = app.viewer;
  if (e.reiter === "navigation") {
    inhalt = `<div class="p-abschnitt">Maussteuerung</div>
      ${Object.entries(NAVIGATION).map(([k, n]) => `<label class="p-wahl"><input type="radio" name="p-nav" value="${k}" ${e.nav.art === k ? "checked" : ""}>
        <span><b>${esc(n.name)}</b><br><span class="p-klein">${esc(n.hilfe)}</span></span></label>`).join("")}
      <label class="p-haupt"><input type="checkbox" id="p-drehpunkt" ${e.nav.drehpunkt ? "checked" : ""}> Drehen um den Punkt unter der Maus</label>
      <label class="p-haupt"><input type="checkbox" id="p-cursor" ${e.nav.zoomZumCursor ? "checked" : ""}> Zoomen zum Mauszeiger</label>
      <div class="p-regler"><span>Zoom-Tempo</span><input type="range" id="p-tempo" min="0.3" max="3" step="0.1" value="${e.nav.tempo}"></div>
      <p class="p-klein">Doppelklick auf ein Bauteil zoomt heran. „Alles zeigen“ oben setzt die Ansicht zurück.</p>`;
  } else {
    inhalt = `<div class="p-abschnitt">Darstellung</div>
      <div class="p-klein" style="margin-top:6px">Beschriftung der Durchbrüche (Nummer · Größe)</div>
      ${[["auto", "Automatisch – Auswahl, Maus darüber und Nahsicht, ohne Überdeckung"], ["alle", "Alle sichtbaren"], ["aus", "Nur Auswahl und Maus darüber"]]
        .map(([k, t]) => `<label class="p-haupt"><input type="radio" name="p-beschr" value="${k}" ${(e.beschriftung || "auto") === k ? "checked" : ""}> ${t}</label>`).join("")}
      <label class="p-haupt"><input type="checkbox" id="p-roentgen" ${e.roentgen ? "checked" : ""}> Röntgen: Modelle blass, Durchbrüche immer sichtbar</label>
      <label class="p-haupt"><input type="checkbox" id="p-rahmen" ${e.boxRahmen ? "checked" : ""}> Rahmen der Schnittbox zeigen</label>
      <label class="p-haupt"><input type="checkbox" id="p-griffe" ${e.griffe ? "checked" : ""}> Schnittebene mit Pfeil zum Verschieben zeigen</label>`;
  }
  const p = $("panel");
  p.innerHTML = kopf + `<div class="p-inhalt">${inhalt}</div>`;

  p.querySelectorAll("[data-reiter]").forEach((b) => b.onclick = () => { ansichtEinstellungen({ reiter: b.dataset.reiter }); panelZeichnen(); });
  p.querySelector(".p-zu").onclick = panelUmschalten;
  const rahmen = p.querySelector("#p-rahmen");
  if (rahmen) rahmen.onchange = (ev) => { ansichtEinstellungen({ boxRahmen: ev.target.checked }); v.boxRahmen = ev.target.checked; v._boxAnwenden(v.box.an); };
  const griffe = p.querySelector("#p-griffe");
  if (griffe) griffe.onchange = (ev) => { ansichtEinstellungen({ griffe: ev.target.checked }); v.schnittGriffeZeigen(ev.target.checked); };  const nav = () => {
    const n = { art: p.querySelector("input[name=p-nav]:checked").value, drehpunkt: p.querySelector("#p-drehpunkt").checked,
      zoomZumCursor: p.querySelector("#p-cursor").checked, tempo: parseFloat(p.querySelector("#p-tempo").value) };
    ansichtEinstellungen({ nav: n });
    v.navigation(n);
    hinweisModus();
  };
  p.querySelectorAll("input[name=p-nav], #p-drehpunkt, #p-cursor, #p-tempo").forEach((i) => i.onchange = nav);
  p.querySelectorAll("input[name=p-beschr]").forEach((r) => r.onchange = () => {
    ansichtEinstellungen({ beschriftung: r.value });
    v.beschriftung = r.value;
  });
  const roe = p.querySelector("#p-roentgen");
  if (roe) roe.onchange = () => roentgen(roe.checked);
}

// ---------------------------------------------------------------- Seitenleiste „Inhalte“: Modelle · Stände

const AUGE = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
const AUGE_ZU = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><path d="M4 4l16 16"/></svg>`;
const OHNE_STAND = "";
const EINREICHUNG = { neu: "neu", geaendert: "geändert" };
const ACHSEN = [["x_mm", "Ost–West", 20000, 10, "mm"], ["y_mm", "Nord–Süd", 20000, 10, "mm"],
  ["z_mm", "Höhe", 10000, 10, "mm"], ["drehung_grad", "Drehung", 180, 0.5, "°"]];

/** Lokale Ausrichtung (nur in diesem Browser) je Projekt. */
function ausrichtungLokal(id, wert) {
  const schluessel = "ausrichtung-" + (app.projekt.name || "projekt");
  const alle = lokal(schluessel) || {};
  if (wert === undefined) return alle[id] || null;
  if (wert === null) delete alle[id]; else alle[id] = wert;
  lokal(schluessel, alle);
  return wert;
}

/** Wirksame Ausrichtung: eigene lokale Verschiebung vor der gemeinsamen des Modell-Eigentümers. */
function ausrichtungVon(id) {
  return ausrichtungLokal(id) || app.zustand.modelle[id]?.ausrichtung || null;
}

function istVerschoben(a) { return !!a && ACHSEN.some(([k]) => Math.abs(a[k] || 0) > 1e-9); }

function staendeAus() { return new Set(lokal("staende-aus-" + (app.projekt.name || "projekt")) || []); }

function inhalteZeichnen() {
  if (!app.viewer) return;
  const v = app.viewer, ansicht = ansichtEinstellungen();
  // Modelle
  const alleModelle = Object.entries(app.zustand.modelle).sort(([a, x], [b, y]) =>
    String(x.aktuell?.name || a).localeCompare(String(y.aktuell?.name || b), "de"));
  const modelle = alleModelle.filter(([, m]) => !m.aktuell?.plan);
  const plaene = alleModelle.filter(([, m]) => m.aktuell?.plan);
  $("i-plaene-kopf").hidden = !plaene.length;
  $("i-plaene").innerHTML = plaene.map(([id, m]) => {
    const an = v.modellSichtbar(id), p = m.aktuell.plan;
    const info = [p.art === "schnitt" ? "Schnitt" : "Grundriss", p.ebene, m.aktuell.stand, m.besitzer].filter(Boolean).join(" · ");
    return `<div class="i-zeile ${an ? "" : "aus"}">
      <div class="i-oben">
        <button class="i-auge ${an ? "" : "zu"}" data-plan-auge="${esc(id)}" ${app.geladeneModelle.has(id) ? "" : "disabled"} title="${an ? "Ausblenden" : "Einblenden"}">${an ? AUGE : AUGE_ZU}</button>
        <span class="i-name" title="${esc(m.aktuell.quelle || "")}">${esc(m.aktuell.name || id)}</span>
        ${m.besitzer === app.absender.firma ? `<button class="i-knopf" data-plan-weg="${esc(id)}" title="Plan für alle entfernen">✕</button>` : ""}
      </div>
      <div class="i-klein" title="${esc(info)}">${esc(info)}</div>
    </div>`;
  }).join("");
  // Während jemand an einem Regler zieht oder eine Zahl tippt, die Modell-Liste nicht neu aufbauen
  const tippt = document.activeElement?.tagName === "INPUT" && document.activeElement.closest(".i-mehr");
  if (!tippt) $("i-modelle").innerHTML = modelle.length ? modelle.map(([id, m]) => {
    const geladen = app.geladeneModelle.has(id), nicht = ansicht.nichtLaden.includes(id);
    const sichtbar = geladen && v.modellSichtbar(id), offen = app.offenesModell === id;
    const a = ausrichtungVon(id), lokalA = ausrichtungLokal(id);
    const info = [(m.aktuell.format || "frag").toUpperCase(), m.aktuell.stand, m.besitzer,
      nicht ? "bei mir nicht geladen" : !geladen ? "lädt …" : "", istVerschoben(a) ? (lokalA ? "verschoben (nur bei mir)" : "ausgerichtet") : ""]
      .filter(Boolean).join(" · ");
    return `<div class="i-zeile ${sichtbar ? "" : "aus"}">
      <div class="i-oben">
        <button class="i-auge ${sichtbar ? "" : "zu"}" data-auge="${esc(id)}" ${geladen ? "" : "disabled"} title="${sichtbar ? "Ausblenden" : "Einblenden"}">${sichtbar ? AUGE : AUGE_ZU}</button>
        <span class="i-name" title="${esc(id)} – ${esc(m.aktuell.quelle || "")}">${esc(m.aktuell.name || id)}</span>
        <button class="i-knopf ${offen ? "an" : ""}" data-mehr="${esc(id)}" title="Kategorien, Ausrichtung (verschieben/drehen), Laden">⌖</button>
      </div>
      <div class="i-klein" title="${esc(info)}">${esc(info)}</div>
      ${offen ? modellMehr(id, m, geladen, nicht) : ""}
    </div>`;
  }).join("") : `<div class="leer">Noch kein Modell. Unten laden oder in Revit: Durchbruchskoordination › Ansichten.</div>`;

  // Prüfläufe (Durchbruch-Stände)
  laeufeZeichnen();

  const leiste = document.querySelector(".inhalte");
  leiste.querySelectorAll("[data-auge]").forEach((b) => b.onclick = () => {
    v.setzeModellSichtbar(b.dataset.auge, !v.modellSichtbar(b.dataset.auge));
    inhalteZeichnen();
  });
  leiste.querySelectorAll("[data-mehr]").forEach((b) => b.onclick = () => {
    app.offenesModell = app.offenesModell === b.dataset.mehr ? null : b.dataset.mehr;
    inhalteZeichnen();
  });
  leiste.querySelectorAll("[data-stand-auge]").forEach((b) => b.onclick = () => {
    const s = staendeAus();
    s.has(b.dataset.standAuge) ? s.delete(b.dataset.standAuge) : s.add(b.dataset.standAuge);
    lokal("staende-aus-" + (app.projekt.name || "projekt"), [...s]);
    allesZeichnen();
  });
  leiste.querySelectorAll("[data-chip]").forEach((c) => c.onclick = () => {
    const s = staendeAus();
    s.delete(c.dataset.stand);
    lokal("staende-aus-" + (app.projekt.name || "projekt"), [...s]);
    $("filter-ich").checked = false;
    $("filter-status").value = c.dataset.chip;
    allesZeichnen();
  });
  leiste.querySelectorAll("[data-plan-auge]").forEach((b) => b.onclick = () => {
    const id = b.dataset.planAuge, an = !v.modellSichtbar(id);
    v.setzeModellSichtbar(id, an);
    // Grundriss einblenden → passendes Geschoss im Grundriss-Modus
    const p = app.zustand.modelle[id]?.aktuell?.plan;
    if (an && p?.art === "grundriss" && p.ebene && app.viewer.modus === "plan" &&
        [...$("geschoss").options].some((o) => o.value === p.ebene)) {
      $("geschoss").value = p.ebene;
      $("geschoss").dispatchEvent(new Event("change"));
    }
    inhalteZeichnen();
  });
  leiste.querySelectorAll("[data-plan-weg]").forEach((b) => b.onclick = async () => {
    const id = b.dataset.planWeg, name = app.zustand.modelle[id]?.aktuell?.name || id;
    if (!confirm(`Plan „${name}“ für alle entfernen?`)) return;
    try {
      await app.ablage.schreibe(app.absender, "modell_entfernt", null, { modell: id });
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      await modelleAbgleichen();
    } catch (e) { zeigeHinweis("Entfernen fehlgeschlagen: " + e.message); }
  });
  leiste.querySelectorAll("[data-zurueck]").forEach((b) => b.onclick = async () => {
    const s = b.dataset.zurueck, name = s || "Ohne Stand";
    const n = eintraege().filter((e) => (e.o.stand || OHNE_STAND) === s && e.o.besitzer === app.absender.firma).length;
    if (!confirm(`Stand „${name}“ zurückziehen?\n\n${n} eigene Durchbrüche verschwinden für alle aus der Koordination, ` +
      `auch ihre Prüf-Entscheidungen. Erneutes Einreichen beginnt von vorn.`)) return;
    b.disabled = true;
    try {
      await app.ablage.schreibe(app.absender, "stand_zurueckgezogen", null, { stand: s });
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      allesZeichnen();
      zeigeHinweis(`Stand „${name}“ zurückgezogen.`);
    } catch (e) {
      console.error(e);
      zeigeHinweis("Zurückziehen fehlgeschlagen: " + e.message);
      b.disabled = false;
    }
  });
  modellMehrVerbinden(leiste);
}

function modellMehr(id, m, geladen, nicht) {
  const kats = app.viewer.kategorien?.get(id) || [];
  const a = ausrichtungVon(id) || {}, eigen = m.besitzer === app.absender.firma, lokalA = ausrichtungLokal(id);
  const zeile = ([k, name, grenze, schritt, einheit]) => {
    const wert = a[k] || 0, g = Math.max(grenze, Math.ceil(Math.abs(wert) * 1.5));
    return `<span>${name}</span><input type="range" data-ausr="${k}" min="${-g}" max="${g}" step="${schritt}" value="${wert}">
      <input type="number" data-ausr-zahl="${k}" step="${schritt}" value="${wert}" title="${einheit}">`;
  };
  return `<div class="i-mehr" data-modell="${esc(id)}">
    ${geladen && kats.length ? `<details><summary>${kats.length} Kategorien</summary><div class="p-kats">${kats.map((k) =>
      `<label><input type="checkbox" data-kat="${esc(k.name)}" ${k.an ? "checked" : ""}> ${esc(k.name)}${k.anzahl ? ` <span class="p-klein">${k.anzahl}</span>` : ""}</label>`).join("")}</div></details>` : ""}
    <div class="p-abschnitt">Ausrichten</div>
    ${geladen ? `<button class="i-breit" data-ausr-punkte title="Denselben Punkt (z. B. Gebäudeecke, Achsschnitt) erst in diesem, dann im Referenzmodell anklicken – zweites Punktpaar für die Drehung">Mit Punkten an anderem Modell ausrichten …</button>
    <div class="ausrichten">${ACHSEN.map(zeile).join("")}</div>
    <div class="reihe">
      <button data-ausr-reset title="${lokalA ? "Eigene Verschiebung verwerfen" : "Auf Ursprungslage"}">Zurücksetzen</button>
      ${eigen ? `<button data-ausr-alle title="Diese Lage gilt dann für alle Beteiligten">Für alle speichern</button>` : ""}
    </div>
    <span class="p-klein">${eigen ? (lokalA ? "Noch nur bei Ihnen – „Für alle speichern“ übernimmt die Lage für alle." : "Lage gilt für alle.")
      : `Gilt nur bei Ihnen. Für alle festlegen kann ${esc(m.besitzer)}.`}</span>`
    : `<span class="p-klein">Modell ist nicht geladen.</span>`}
    <label class="p-klein" title="Spart Zeit bei vielen oder großen Modellen. Für andere ändert sich nichts.">
      <input type="checkbox" data-nicht ${nicht ? "checked" : ""}> bei mir nicht laden</label>
    ${eigen ? `<button class="i-entfernen" data-entfernen title="Das Modell verschwindet bei allen aus dem Viewer. Neu veröffentlichen holt es zurück.">Modell für alle entfernen</button>`
      : `<span class="p-klein">Entfernen kann nur ${esc(m.besitzer)}.</span>`}
  </div>`;
}

function modellMehrVerbinden(leiste) {
  const box = leiste.querySelector(".i-mehr");
  if (!box) return;
  const id = box.dataset.modell, v = app.viewer;
  box.querySelectorAll("input[data-kat]").forEach((i) => i.onchange = () => v.setzeKategorieSichtbar(id, i.dataset.kat, i.checked));
  const lesen = () => {
    const a = { modell: id };
    for (const [k] of ACHSEN) a[k] = parseFloat(box.querySelector(`[data-ausr-zahl="${k}"]`).value) || 0;
    return a;
  };
  const anwenden = () => { const a = lesen(); ausrichtungLokal(id, a); v.ausrichten(id, a); };
  box.querySelectorAll("input[data-ausr]").forEach((r) => r.oninput = () => {
    box.querySelector(`[data-ausr-zahl="${r.dataset.ausr}"]`).value = r.value;
    anwenden();
  });
  box.querySelectorAll("input[data-ausr-zahl]").forEach((n) => {
    n.oninput = () => {
      const r = box.querySelector(`[data-ausr="${n.dataset.ausrZahl}"]`), w = parseFloat(n.value) || 0;
      if (Math.abs(w) > parseFloat(r.max)) { r.max = Math.ceil(Math.abs(w) * 1.5); r.min = -r.max; }
      r.value = w;
      anwenden();
    };
    n.onchange = () => inhalteZeichnen();
  });
  box.querySelectorAll("input[data-ausr]").forEach((r) => r.onchange = () => inhalteZeichnen());
  const reset = box.querySelector("[data-ausr-reset]");
  if (reset) reset.onclick = () => {
    if (ausrichtungLokal(id)) ausrichtungLokal(id, null);
    else if (app.zustand.modelle[id]?.besitzer === app.absender.firma && app.zustand.modelle[id]?.ausrichtung) {
      ausrichtungLokal(id, { modell: id, x_mm: 0, y_mm: 0, z_mm: 0, drehung_grad: 0 });   // Null-Lage, bis „Für alle speichern“
    }
    v.ausrichten(id, ausrichtungVon(id));
    inhalteZeichnen();
  };
  const alle = box.querySelector("[data-ausr-alle]");
  if (alle) alle.onclick = async () => {
    alle.disabled = true;
    try {
      await app.ablage.schreibe(app.absender, "modell_ausrichtung", null, lesen());
      ausrichtungLokal(id, null);
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      v.ausrichten(id, ausrichtungVon(id));
      zeigeHinweis("Ausrichtung für alle gespeichert.");
    } catch (e) {
      console.error(e);
      zeigeHinweis("Speichern fehlgeschlagen: " + e.message);
    }
    inhalteZeichnen();
  };
  const punkte = box.querySelector("[data-ausr-punkte]");
  if (punkte) punkte.onclick = () => zweiPunkteAusrichten(id);
  const entfernen = box.querySelector("[data-entfernen]");
  if (entfernen) entfernen.onclick = async () => {
    const name = app.zustand.modelle[id]?.aktuell?.name || id;
    if (!confirm(`„${name}“ für alle aus dem Viewer entfernen?\n\nDie Dateien bleiben im Projektordner. Neu veröffentlichen holt das Modell zurück.`)) return;
    entfernen.disabled = true;
    try {
      await app.ablage.schreibe(app.absender, "modell_entfernt", null, { modell: id });
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      await modelleAbgleichen();
      zeigeHinweis(`„${name}“ entfernt.`);
    } catch (e) {
      console.error(e);
      zeigeHinweis("Entfernen fehlgeschlagen: " + e.message);
      entfernen.disabled = false;
    }
  };
  box.querySelector("input[data-nicht]").onchange = (ev) => {
    const liste = new Set(ansichtEinstellungen().nichtLaden);
    ev.target.checked ? liste.add(id) : liste.delete(id);
    ansichtEinstellungen({ nichtLaden: [...liste] });
    if (ev.target.checked) { v.setzeModellSichtbar(id, false); zeigeHinweis("Wird beim nächsten Öffnen nicht mehr geladen."); inhalteZeichnen(); }
    else modelleLaden();
  };
}

/**
 * Modell an einem anderen ausrichten: Punkt A1 in diesem Modell, gleicher Punkt B1 im Referenzmodell,
 * optional A2/B2 für die Drehung um die Senkrechte. Ergebnis wie die Regler: lokal, „Für alle speichern“ beim Besitzer.
 */
async function zweiPunkteAusrichten(id) {
  const v = app.viewer, name = app.zustand.modelle[id]?.aktuell?.name || id;
  v.punktMarkenWeg();
  const schritt = async (text, eigen) => {
    zeigeHinweis(text);
    $("viewer").focus();
    for (;;) {
      const t = await v.punktWaehlen();
      if (!t) return null;
      if (eigen && t.modell !== id) { zeigeHinweis(`Bitte auf „${name}“ klicken. ${text}`); continue; }
      if (!eigen && t.modell === id) { zeigeHinweis(`Bitte auf das Referenzmodell klicken. ${text}`); continue; }
      v.punktMarke(t.punkt, eigen ? 0xbe0a26 : 0x3b6d11);
      return t;
    }
  };
  const a1 = await schritt(`Ausrichten 1/4: Punkt an „${name}“ anklicken (rastet auf Ecken ein) – Esc bricht ab`, true);
  if (!a1) { v.punktMarkenWeg(); hinweisModus(); return; }
  const b1 = await schritt("Ausrichten 2/4: denselben Punkt im Referenzmodell anklicken", false);
  if (!b1) { v.punktMarkenWeg(); hinweisModus(); return; }
  const a2 = await schritt(`Ausrichten 3/4: zweiten Punkt an „${name}“ für die Drehung – Esc = nur verschieben`, true);
  const b2 = a2 ? await schritt("Ausrichten 4/4: denselben zweiten Punkt im Referenzmodell", false) : null;

  const alt = ausrichtungVon(id) || {};
  const w0 = ((alt.drehung_grad || 0) * Math.PI) / 180;
  const t0 = new THREE.Vector3((alt.x_mm || 0) / 1000, (alt.z_mm || 0) / 1000, -(alt.y_mm || 0) / 1000);
  let w = 0;
  if (a2 && b2) {
    const da = a2.punkt.clone().sub(a1.punkt), db = b2.punkt.clone().sub(b1.punkt);
    w = Math.atan2(-db.z, db.x) - Math.atan2(-da.z, da.x);
  }
  const c = v.ausrichtungsMitte(id);
  const t = c.clone().add(t0).sub(a1.punkt).applyMatrix4(new THREE.Matrix4().makeRotationY(w)).add(b1.punkt).sub(c);
  let grad = ((w0 + w) * 180) / Math.PI;
  grad = ((grad + 540) % 360) - 180;
  const a = { modell: id, x_mm: Math.round(t.x * 1000), y_mm: Math.round(-t.z * 1000), z_mm: Math.round(t.y * 1000),
    drehung_grad: Math.round(grad * 1000) / 1000 };
  ausrichtungLokal(id, a);
  v.ausrichten(id, a);
  setTimeout(() => v.punktMarkenWeg(), 2500);
  app.offenesModell = id;
  inhalteZeichnen();
  zeigeHinweis(`„${name}“ ausgerichtet${a2 && b2 ? " (verschoben und gedreht)" : " (verschoben)"} – gilt erst bei Ihnen. ` +
    (app.zustand.modelle[id]?.besitzer === app.absender.firma ? "„Für alle speichern“ übernimmt die Lage für alle." : ""));
}

// ---------------------------------------------------------------- Reiter der Seitenleiste

/** Reiter links: Modelle · Prüflauf · Werkzeuge. Der gewählte bleibt im Browser gemerkt. */
function reiterEinrichten() {
  let gemerkt = null;
  try { gemerkt = localStorage.getItem("dbk.reiter"); } catch { /* ohne Speicher */ }
  for (const k of document.querySelectorAll(".reiter [data-reiter]")) k.onclick = () => reiterZeigen(k.dataset.reiter);
  reiterZeigen(gemerkt || "modelle");
}

function reiterZeigen(name) {
  if (!document.querySelector(`.r-seite[data-seite="${name}"]`)) name = "modelle";
  for (const k of document.querySelectorAll(".reiter [data-reiter]")) {
    k.classList.toggle("an", k.dataset.reiter === name);
    k.setAttribute("aria-selected", k.dataset.reiter === name);
  }
  for (const s of document.querySelectorAll(".r-seite")) s.hidden = s.dataset.seite !== name;
  try { localStorage.setItem("dbk.reiter", name); } catch { /* ohne Speicher */ }
}

// ---------------------------------------------------------------- Prüfläufe (Reiter „Prüflauf“)
//
// Ein Prüflauf = ein Stand: Durchbrüche aus Revit („Einreichen“) oder aus IFC (hier hineinziehen).
// Je Prüflauf eigene Anzeige: Farben nach Status oder eigene Farben je Art (Familie bzw. IFC-Typ).

const PALETTE = ["#2f6fdf", "#d6457a", "#16a394", "#8a5cf6", "#e08a1e", "#0e7490", "#b45309", "#4d7c0f", "#be123c", "#6366f1"];

const artVon = (o) => o.daten?.familie || o.daten?.kategorie || "Durchbruch";

/** Einstellungen je Prüflauf (nur im eigenen Browser): {modus: "status"|"eigen", farben: {Art: "#hex"}}. */
function laufEinstellung(stand, neu) {
  const alle = ansichtEinstellungen().laeufe || {};
  if (neu) ansichtEinstellungen({ laeufe: { ...alle, [stand]: { ...(alle[stand] || {}), ...neu } } });
  return { modus: "status", farben: {}, ...((ansichtEinstellungen().laeufe || {})[stand] || {}) };
}

/** Arten eines Prüflaufs mit Anzahl, sortiert. */
function laufArten(stand) {
  const m = new Map();
  for (const o of app.zustand.objekte.values()) {
    if (!o.daten || o.geloescht || (o.stand || OHNE_STAND) !== stand) continue;
    m.set(artVon(o), (m.get(artVon(o)) || 0) + 1);
  }
  return [...m].sort((a, b) => a[0].localeCompare(b[0], "de"));
}

function laufFarbe(stand, art) {
  const l = laufEinstellung(stand);
  if (l.farben[art]) return l.farben[art];
  const i = laufArten(stand).findIndex(([a]) => a === art);
  return PALETTE[Math.max(0, i) % PALETTE.length];
}

/** Farbe eines Durchbruchs im 3D: undefined = Statusfarbe. */
function objektFarbe(o) {
  const s = o.stand || OHNE_STAND;
  return laufEinstellung(s).modus === "eigen" ? parseInt(laufFarbe(s, artVon(o)).slice(1), 16) : undefined;
}

/** Neu angelegte, noch leere Prüfläufe (bis die erste IFC eingereicht ist) – nur im eigenen Browser. */
function laeufeNeu(liste) {
  const k = "laeufe-neu-" + (app.projekt.name || "projekt");
  if (liste) lokal(k, liste);
  return lokal(k) || [];
}

function laufAnlegen() {
  const vorhanden = new Set([...Object.values(app.zustand.staende).map((s) => s.stand), ...laeufeNeu()]);
  let n = vorhanden.size + 1;
  while (vorhanden.has(`Prüflauf ${n}`)) n++;
  const d = dialog(`<h2>Neuer Prüflauf</h2>
    <p class="p-klein">Ein Prüflauf sammelt Durchbrüche, die gemeinsam geprüft werden – z. B. „EG Rohbau“ oder „Kernbohrungen ELT“.
      Danach die IFC mit den Durchbrüchen in den Block ziehen. Aus Revit entsteht ein Prüflauf beim Einreichen eines Stands.</p>
    <label>Name<input id="l-name" value="Prüflauf ${n}"></label>
    <div id="l-fehler" class="fehlermeldung"></div>
    <div class="reihe"><button id="l-abbrechen">Abbrechen</button><button id="l-ok">Anlegen</button></div>`);
  const feld = d.querySelector("#l-name");
  feld.select();
  d.querySelector("#l-abbrechen").onclick = schliesseDialog;
  const ok = () => {
    const name = feld.value.trim();
    if (!name) return (d.querySelector("#l-fehler").textContent = "Bitte einen Namen angeben.");
    if (vorhanden.has(name)) return (d.querySelector("#l-fehler").textContent = "Diesen Prüflauf gibt es schon.");
    laeufeNeu([...laeufeNeu(), name]);
    schliesseDialog();
    reiterZeigen("pruefung");
    inhalteZeichnen();
  };
  d.querySelector("#l-ok").onclick = ok;
  feld.onkeydown = (e) => { if (e.key === "Enter") ok(); };
}

/** Ablagefeld (Klick oder Ziehen) für IFC-Dateien einrichten. */
function ifcAblage(feld, eingabe, nimm) {
  const pruefe = (datei) => {
    if (!datei) return;
    if (!/\.ifc$/i.test(datei.name)) { zeigeHinweis("Bitte eine IFC-Datei mit den Durchbrüchen wählen."); return; }
    nimm(datei);
  };
  eingabe.onchange = () => { pruefe(eingabe.files[0]); eingabe.value = ""; };
  feld.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); eingabe.click(); } };
  feld.ondragover = (e) => { e.preventDefault(); feld.classList.add("ueber"); };
  feld.ondragleave = () => feld.classList.remove("ueber");
  feld.ondrop = (e) => { e.preventDefault(); feld.classList.remove("ueber"); pruefe(e.dataTransfer.files[0]); };
}

/** Die Prüflauf-Blöcke: Name, Zahlen, Runden, Farben, Ablage für IFC. */
function laeufeZeichnen() {
  const liste = $("i-staende");
  if (liste.contains(document.activeElement) && document.activeElement.type === "color") return;   // Farbwähler offen
  const z = app.zustand, firma = app.absender.firma, aus = staendeAus(), heute = new Date().toISOString().slice(0, 10);
  const laeufe = new Map();
  for (const e of eintraege()) {
    const s = e.o.stand || OHNE_STAND;
    if (!laeufe.has(s)) laeufe.set(s, { anzahl: 0, firmen: new Set(), neu: 0, ifc: false, revit: false, [OFFEN]: 0, [BLOCKIERT]: 0, [FREIGABE]: 0 });
    const l = laeufe.get(s);
    l.anzahl++;
    l.firmen.add(e.o.besitzer);
    if (e.o.einreichung === "neu" || e.o.einreichung === "geaendert") l.neu++;
    if (e.o.daten?.revit_unique_id) l.revit = true; else if (e.o.daten?.quelle || e.o.daten?.ifc_guid) l.ifc = true;
    l[e.gs.wirkung] = (l[e.gs.wirkung] || 0) + 1;
  }
  const neue = laeufeNeu().filter((n) => !laeufe.has(n));
  if (neue.length !== laeufeNeu().length) laeufeNeu(neue);   // inzwischen eingereicht
  const namen = [...laeufe.keys()].sort((a, b) => (a === OHNE_STAND) - (b === OHNE_STAND) || a.localeCompare(b, "de"));

  const block = (s, l) => {
    const an = !aus.has(s), eigen = l ? l.firmen.has(firma) : true;
    const info = z.staende[`${firma}|${s}`] || Object.values(z.staende).find((x) => x.stand === s);
    const unter = l ? [[...l.firmen].join(", "), l.revit ? "aus Revit" : l.ifc ? "aus IFC" : "", info ? "eingereicht " + zeit(info.zeit) : "",
      l.neu ? `${l.neu} neu/geändert` : ""].filter(Boolean).join(" · ") : "leer – noch keine Durchbrüche";
    const chip = (w, t) => l?.[w] ? `<span class="pill ${w}" data-chip="${w}" data-stand="${esc(s)}" title="${t} – nur diese zeigen">${l[w]}</span>` : "";
    const runden = Object.values(z.runden).filter((r) => (r.stand ?? null) === s)
      .sort((a, b) => String(b.eingereicht || b.gestartet || "").localeCompare(String(a.eingereicht || a.gestartet || ""))).slice(0, 2);
    const rundenHtml = runden.map((r) => {
      const frist = r.frist ? ` · <span class="${r.frist < heute ? "ueberfaellig" : ""}">Frist ${esc(new Date(r.frist).toLocaleDateString("de-DE"))}</span>` : "";
      return `<div class="lauf-runde">${esc(r.name || "Runde")} · ${esc(zeit(r.eingereicht || r.gestartet))}${frist}</div>`;
    }).join("");
    const e = laufEinstellung(s), arten = l ? laufArten(s) : [];
    const farben = l ? `<div class="lauf-farbe">
        <div class="segment farb-modus" title="Farben dieses Prüflaufs im 3D">
          <button data-lauf-modus="status" data-lauf="${esc(s)}" class="${e.modus !== "eigen" ? "an" : ""}">nach Status</button>
          <button data-lauf-modus="eigen" data-lauf="${esc(s)}" class="${e.modus === "eigen" ? "an" : ""}">eigene Farben</button></div>
        ${e.modus === "eigen" ? arten.map(([art, n]) => `<label class="farb-zeile" title="Farbe für „${esc(art)}“">
          <input type="color" data-lauf-farbe="${esc(s)}" data-art="${esc(art)}" value="${laufFarbe(s, art)}">
          <span>${esc(art)}</span><span class="zahl">${n}</span></label>`).join("") : ""}
      </div>` : "";
    const ablage = eigen && !(l?.revit) ? `<label class="lauf-ablage" tabindex="0" data-lauf-ablage="${esc(s)}"
        title="IFC mit den Durchbrüchen hierher ziehen oder klicken – wird als neue Runde dieses Prüflaufs eingereicht">
        <input type="file" accept=".ifc" hidden>${l ? "IFC hierher ziehen – neue Runde" : "IFC mit Durchbrüchen hierher ziehen oder klicken"}</label>`
      : l?.revit && eigen ? `<div class="p-klein">Neue Runde: in Revit „Einreichen“</div>` : "";
    return `<div class="lauf ${an ? "" : "aus"} ${l ? "" : "leer"}">
      <div class="i-oben">
        ${l ? `<button class="i-auge ${an ? "" : "zu"}" data-stand-auge="${esc(s)}" title="${an ? "Ausblenden" : "Einblenden"}">${an ? AUGE : AUGE_ZU}</button>` : ""}
        <span class="i-name">${esc(s || "Ohne Stand")}</span>${l ? `<span class="p-klein">${l.anzahl}</span>` : ""}
        ${l && eigen ? `<button class="i-knopf" data-zurueck="${esc(s)}" title="Prüflauf zurückziehen – alle eigenen Durchbrüche darin verschwinden für alle">↶</button>` : ""}
        ${l ? "" : `<button class="i-knopf" data-lauf-verwerfen="${esc(s)}" title="Leeren Prüflauf verwerfen">✕</button>`}
      </div>
      <div class="i-klein" title="${esc(unter)}">${esc(unter)}</div>
      ${l ? `<div class="i-chips">${chip(OFFEN, "In Prüfung")}${chip(BLOCKIERT, "Abgelehnt")}${chip(FREIGABE, "Freigegeben")}</div>` : ""}
      ${rundenHtml}${farben}${ablage}
    </div>`;
  };
  liste.innerHTML = namen.length || neue.length ? [...namen.map((s) => block(s, laeufe.get(s))), ...neue.map((s) => block(s, null))].join("")
    : `<div class="leer">Noch kein Prüflauf. Unten „+ Prüflauf“ anlegen oder in Revit einreichen.</div>`;

  liste.querySelectorAll("[data-lauf-modus]").forEach((b) => b.onclick = () => {
    laufEinstellung(b.dataset.lauf, { modus: b.dataset.laufModus });
    allesZeichnen();
  });
  liste.querySelectorAll("[data-lauf-farbe]").forEach((inp) => {
    const setzen = () => {
      const s = inp.dataset.laufFarbe;
      laufEinstellung(s, { farben: { ...laufEinstellung(s).farben, [inp.dataset.art]: inp.value } });
      allesZeichnen();
    };
    inp.oninput = setzen;
    inp.onchange = () => { setzen(); inp.blur(); inhalteZeichnen(); };
  });
  liste.querySelectorAll("[data-lauf-ablage]").forEach((f) => ifcAblage(f, f.querySelector("input"), (datei) => durchbruchDialog(datei, f.dataset.laufAblage)));
  liste.querySelectorAll("[data-lauf-verwerfen]").forEach((b) => b.onclick = () => {
    laeufeNeu(laeufeNeu().filter((n) => n !== b.dataset.laufVerwerfen));
    inhalteZeichnen();
  });
}

/** Legende unten: Statusfarben plus die eigenen Farben der Prüfläufe, die so eingestellt sind. */
function legendeZeichnen() {
  const aus = staendeAus();
  const staende = [...new Set([...app.zustand.objekte.values()].filter((o) => o.daten && !o.geloescht).map((o) => o.stand || OHNE_STAND))]
    .filter((s) => !aus.has(s));
  const eigen = staende.filter((s) => laufEinstellung(s).modus === "eigen");
  const teile = [];
  if (eigen.length < staende.length || !staende.length) {
    teile.push(`<span><i style="background:#EF9F27"></i>In Prüfung</span><span><i style="background:#E24B4A"></i>Abgelehnt</span>
      <span><i style="background:#639922"></i>Freigegeben</span>`);
  }
  const farbig = eigen.flatMap((s) => laufArten(s).map(([art]) => [s, art]));
  teile.push(...farbig.slice(0, 8).map(([s, art]) => `<span><i style="background:${laufFarbe(s, art)}"></i>${esc(s || "Ohne Stand")} · ${esc(art)}</span>`));
  if (farbig.length > 8) teile.push(`<span>+ ${farbig.length - 8} weitere</span>`);
  if (eigen.length) teile.push(`<span><i style="background:#a1a1aa"></i>Entfällt</span>`);
  $("legende").innerHTML = teile.join("");
}

/** Ablagefeld „+ Modell laden“: Klick oder Ziehen und Ablegen. */
function ladenFeld() {
  const feld = $("i-laden"), eingabe = $("i-datei");
  const nimm = (datei) => {
    if (!datei) return;
    if (!/\.(ifc|fbx)$/i.test(datei.name)) { zeigeHinweis("Bitte eine IFC- oder FBX-Datei wählen."); return; }
    hochladeWahl(datei);
  };
  // „+ Prüflauf“: Klick legt einen leeren Prüflauf an, eine hineingezogene IFC startet direkt einen neuen
  const lFeld = $("i-lauf-neu");
  lFeld.onclick = (e) => { e.preventDefault(); laufAnlegen(); };
  lFeld.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); laufAnlegen(); } };
  lFeld.ondragover = (e) => { e.preventDefault(); lFeld.classList.add("ueber"); };
  lFeld.ondragleave = () => lFeld.classList.remove("ueber");
  lFeld.ondrop = (e) => {
    e.preventDefault(); lFeld.classList.remove("ueber");
    const datei = e.dataTransfer.files[0];
    if (datei && /\.ifc$/i.test(datei.name)) durchbruchDialog(datei);
    else if (datei) zeigeHinweis("Bitte eine IFC-Datei mit den Durchbrüchen wählen.");
  };
  eingabe.onchange = () => { nimm(eingabe.files[0]); eingabe.value = ""; };
  feld.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); eingabe.click(); } };
  feld.ondragover = (e) => { e.preventDefault(); feld.classList.add("ueber"); };
  feld.ondragleave = () => feld.classList.remove("ueber");
  feld.ondrop = (e) => { e.preventDefault(); feld.classList.remove("ueber"); nimm(e.dataTransfer.files[0]); };
}

// ---------------------------------------------------------------- Daten aufbereiten

function eintraege() {
  const z = app.zustand, a = app.absender;
  const warten = new Set(z.wartetAuf({ firma: a.firma, rolle: a.rolle }));
  return [...z.objekte.values()].map((o) => {
    const gs = z.gesamtstatus(o.id);
    return { id: o.id, o, gs, wartet: warten.has(o.id) };
  }).sort((x, y) => String(x.o.daten.nummer).localeCompare(String(y.o.daten.nummer), "de", { numeric: true }));
}

function gefiltert(alle) {
  const suche = $("suche").value.trim().toLowerCase();
  const status = $("filter-status").value;
  const ich = $("filter-ich").checked;
  const geschoss = $("geschoss").value;
  const aus = staendeAus(), tf = app.terminFilter;
  return alle.filter((e) => {
    if (aus.has(e.o.stand || OHNE_STAND)) return false;
    if (tf) {
      if (!e.o.runden.includes(tf.runde) || e.o.entfaellt) return false;
      if (tf.rolle) { const x = e.gs.rollen[tf.rolle]; if (!x || x.stufe !== PFLICHT || x.status) return false; }
    }
    if (ich && !e.wartet) return false;
    if (status && e.gs.wirkung !== status) return false;
    if (geschoss && e.o.daten.ebene !== geschoss) return false;
    if (suche) {
      const text = [e.o.daten.nummer, e.o.daten.groesse, ...(e.o.daten.gewerke || []),
        ...e.o.verlauf.map((v) => v.daten.text || v.daten.kommentar || "")].join(" ").toLowerCase();
      if (!text.includes(suche)) return false;
    }
    return true;
  });
}

/** Runde, in der ein Durchbruch gerade geprüft wird (letzte Einreichung seines Stands). */
function rundeVon(o) {
  return app.zustand.staende[`${o.besitzer}|${o.stand || ""}`]?.runde || o.runden.at(-1) || null;
}

/** Frist dieser Runde – mit Rolle: deren eigene Frist, sonst die der Runde. */
function fristVon(o, rolle = null) {
  const r = app.zustand.runden[rundeVon(o)];
  if (!r) return null;
  return (rolle && r.rollenfristen?.[rolle]) || r.frist || null;
}

const heuteIso = () => new Date().toISOString().slice(0, 10);

/** Pflichtrollen ohne Entscheidung, deren Frist vorbei ist. */
function ueberfaelligeRollen(o, gs) {
  if (o.entfaellt || gs.wirkung !== OFFEN) return [];
  const heute = heuteIso();
  return Object.entries(gs.rollen).filter(([r, x]) => x.stufe === PFLICHT && !x.status)
    .filter(([r]) => { const f = fristVon(o, r); return f && f < heute; }).map(([r]) => r);
}

/** Überfällig: eine Pflichtrolle hat ihre Frist verpasst. */
function ueberfaellig(o, gs) { return ueberfaelligeRollen(o, gs).length > 0; }

function statusName(gs) {
  if (gs.status === "in_pruefung") return gs.geaendert ? "Geändert – in Prüfung" : "In Prüfung";
  return app.projekt.statusDef(gs.status)?.name || gs.status;
}

function zeit(iso) {
  return new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function wirtText(d) {
  const w = d.wirt || {};
  return [w.kategorie === "Wände" ? "Wand" : w.kategorie === "Geschossdecken" ? "Decke" : w.kategorie,
    w.tragend ? "tragend" : w.tragend === false ? "nicht tragend" : ""].filter(Boolean).join(" ");
}

/** Prüfstand eines Durchbruchs als Texte – dieselben Werte wie die DBK-Parameter in Revit (rueckfluss.werte). */
function pruefWerte(o) {
  const z = app.zustand, p = app.projekt;
  const gs = z.gesamtstatus(o.id);
  const status = o.entfaellt ? "Entfällt" : gs.status === "in_pruefung" ? "In Prüfung" : (p.statusDef(gs.status)?.name || gs.status);
  let gueltig = Object.keys(gs.rollen).map((r) => o.gueltigeEntscheidung(r)).filter(Boolean);
  if (gs.wirkung === BLOCKIERT) gueltig = gueltig.filter((e) => p.wirkung(e.daten.wert) === BLOCKIERT);
  const reihe = (e) => `${e.zeit}|${e.firma}|${String(e.seq).padStart(9, "0")}`;
  const ent = gueltig.sort((a, b) => reihe(a).localeCompare(reihe(b))).at(-1);
  const letzter = [...o.verlauf].reverse().find((e) => e.daten?.kommentar || e.daten?.text);
  const rolle = ent && (p.rollen.find((r) => r.id === ent.rolle)?.name || ent.rolle);
  return {
    Status: status,
    Kommentar: letzter ? (letzter.daten.kommentar || letzter.daten.text) : "",
    Datum: ent ? new Date(ent.zeit).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "",
    Entschieden_Rolle: rolle || "",
    Entschieden_Person: ent ? `${ent.name} (${ent.firma})` : "",
    Stand: o.stand || "",
    Runde: (o.runden.at(-1) && z.runden[o.runden.at(-1)]?.name) || "",
    Frist: fristVon(o) || "",
  };
}

function herunterladen(name, inhalt, typ = "application/octet-stream") {
  const url = URL.createObjectURL(new Blob([inhalt], { type: typ }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

const datumZeit = (iso) => new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const EINREICHUNG_TEXT = { neu: "neu", geaendert: "geändert", unveraendert: "unverändert", entfaellt: "entfällt" };

function verlaufArt(e) {
  if (e.art === "status") return app.projekt.statusDef(e.daten.wert)?.name || e.daten.wert;
  if (e.art === "eingereicht") return EINREICHUNG_TEXT[e.daten.einreichung] ? `eingereicht (${EINREICHUNG_TEXT[e.daten.einreichung]})` : "eingereicht";
  if (e.art === "geaendert") return "geändert";
  if (e.art === "nachricht") return "";
  return e.art;
}

/** Ein Durchbruch aufbereitet für Excel, PDF und BCF (siehe berichte.js). */
function berichtEintrag(o) {
  const z = app.zustand, p = app.projekt, d = o.daten || {}, g = d.geometrie || {};
  const gs = z.gesamtstatus(o.id), w = pruefWerte(o);
  const rollen = {};
  for (const r of p.rollen) {
    const x = gs.rollen[r.id];
    if (!x) continue;
    rollen[r.name || r.id] = x.status ? (p.statusDef(x.status)?.name || x.status) + (x.stufe === INFO_STUFE ? " (Info)" : "")
      : x.veraltet ? "erneut prüfen" : x.stufe === PFLICHT ? "offen" : x.stufe === INFO_STUFE ? "Info" : "";
  }
  const wartet = Object.entries(gs.rollen).filter(([, x]) => x.stufe === PFLICHT && x.wirkung !== FREIGABE).map(([r]) => p.rollenName(r));
  const mitte = d.ausrichtung?.mitte_mm || (g.min && g.max ? g.min.map((v, i) => (v + g.max[i]) / 2) : [0, 0, 0]);
  return {
    id: o.id, nummer: String(d.nummer ?? o.id), modell: d.modell || o.id.split(":")[0], stand: o.stand || "", ebene: d.ebene || "",
    lage: d.lage || "", masseText: masseText(d), masse: g.masse || {}, uk: d.uk_mm, ok: d.ok_mm, wirt: wirtText(d),
    status: w.Status, wirkung: o.entfaellt ? "entfaellt" : gs.wirkung,
    pflicht: gs.pflicht_gesamt ? `${gs.pflicht_erfuellt}/${gs.pflicht_gesamt}` : "",
    wartetAuf: o.entfaellt ? "" : wartet.join(", "), einreichung: EINREICHUNG_TEXT[o.einreichung] || "",
    runde: w.Runde, frist: w.Frist, ueberfaellig: ueberfaellig(o, gs),
    entschieden: { rolle: w.Entschieden_Rolle, person: w.Entschieden_Person, datum: w.Datum }, kommentar: w.Kommentar,
    rollen, mitte, ifcGuid: d.ifc_guid || "",
    verlauf: o.verlauf.map((e) => ({ id: e.id, iso: e.zeit, zeit: datumZeit(e.zeit), wer: `${e.name} (${p.rollenName(e.rolle)})`,
      art: verlaufArt(e), text: e.daten?.text || e.daten?.kommentar || "" })),
  };
}

function rollenUebersicht(objekte) {
  const z = app.zustand;
  return app.projekt.rollen.map((r) => {
    const n = { name: r.name || r.id, frei: 0, abgelehnt: 0, offen: 0, andere: 0 };
    for (const o of objekte) {
      if (o.entfaellt) continue;
      const x = z.gesamtstatus(o.id).rollen[r.id];
      if (!x) continue;
      if (x.wirkung === FREIGABE) n.frei++;
      else if (x.wirkung === BLOCKIERT) n.abgelehnt++;
      else if (x.status) n.andere++;
      else if (x.stufe === PFLICHT) n.offen++;
    }
    return n;
  }).filter((n) => n.frei + n.abgelehnt + n.offen + n.andere > 0);
}

/** 3D- und Grundrissbild je Durchbruch; erst alle 3D, dann alle Grundrisse (spart Umschalten). */
async function bilderAufnehmen(ids, mitPlan, melden, abgebrochen) {
  const v = app.viewer, bilder = new Map(ids.map((id) => [id, {}]));
  const merk = v.aufnahmeBeginnen();
  v.labels.style.visibility = "hidden";
  try {
    for (const [art, schluessel] of mitPlan ? [["3d", "d3"], ["plan", "plan"]] : [["3d", "d3"]]) {
      for (let i = 0; i < ids.length; i++) {
        if (abgebrochen()) throw new Error("abgebrochen");
        melden(`${art === "3d" ? "3D-Bilder" : "Grundrisse"} ${i + 1} / ${ids.length} …`);
        bilder.get(ids[i])[schluessel] = await v.aufnahme(ids[i], art);
      }
    }
  } finally {
    await v.aufnahmeEnden(merk);
    v.labels.style.visibility = "";
    const s = schnittAktiv();
    if (s) schnittAktivieren(s.id);
  }
  return bilder;
}

/** Ausgaben und BCF: Excel, PDF-Prüfbericht, BCF 2.1, IFC; BCF einlesen. */
function ausgabeDialog() {
  const aus = staendeAus();
  const alle = eintraege().filter((e) => !aus.has(e.o.stand || OHNE_STAND) && e.o.daten?.geometrie);
  const sichtbar = gefiltert(alle);
  const d = dialog(`<h2>Ausgabe und BCF</h2>
    <label>Welche Durchbrüche?<select id="a-umfang">
      <option value="filter">Wie in der Liste gefiltert (${sichtbar.length})</option>
      <option value="alle" ${sichtbar.length ? "" : "selected"}>Alle sichtbaren Stände (${alle.length})</option></select></label>
    <label class="haken"><input type="checkbox" id="a-entfallen"> Entfallene mit ausgeben</label>
    <label class="haken" title="3D-Ausschnitt (Box 2 m) und Grundriss je Durchbruch – dauert etwa 1 s je Durchbruch">
      <input type="checkbox" id="a-bilder" checked> Bilder für PDF und BCF (3D und Grundriss)</label>
    <div class="wahl">
      <button id="a-excel"><b>Excel-Liste</b><span>Eine Zeile je Durchbruch: Maße, Lage, Status, Entscheidungen je Rolle, Frist</span></button>
      <button id="a-pdf"><b>PDF-Prüfbericht</b><span>Deckblatt mit Zusammenfassung, je Durchbruch eine halbe Seite mit Daten, Verlauf, 3D-Bild und Grundriss</span></button>
      <button id="a-bcf"><b>BCF 2.1</b><span>Je Durchbruch ein Thema mit Status, Verlauf als Kommentare, Blickpunkt und Bild – für Solibri, BIMcollab, Revit, Archicad …</span></button>
      <button id="a-ifc"><b>Durchbrüche als IFC</b><span>IFC4 „Provision for Void“ mit Maßen und Prüfstatus (Eigenschaftssatz DBK_Pruefung) – für Archicad, Allplan und andere</span></button>
    </div>
    <div class="p-abschnitt">Einlesen</div>
    <label class="wahl-datei"><input type="file" id="a-bcf-datei" accept=".bcf,.bcfzip,.zip" hidden>
      <b>BCF einlesen</b><span>Kommentare aus einer BCF-Datei übernehmen; Status nur nach Ihrer Bestätigung</span></label>
    <div id="a-lauf" class="p-klein"></div>
    <div id="a-fehler" class="fehlermeldung"></div>
    <div class="reihe"><button id="a-stopp" hidden>Abbrechen</button><button id="a-zu">Schließen</button></div>`);
  let abbruch = false;
  const melden = (t) => { d.querySelector("#a-lauf").textContent = t; };
  const fehler = (t) => { d.querySelector("#a-fehler").textContent = t; };
  d.querySelector("#a-zu").onclick = schliesseDialog;
  d.querySelector("#a-stopp").onclick = () => { abbruch = true; };
  d.querySelector("#a-bcf-datei").onchange = (ev) => { const f = ev.target.files[0]; if (f) bcfImportDialog(f); };
  const auswahl = () => (d.querySelector("#a-umfang").value === "alle" ? alle : sichtbar)
    .filter((e) => d.querySelector("#a-entfallen").checked || !e.o.entfaellt);
  const datum = new Date().toISOString().slice(0, 10);
  const info = () => ({ projekt: app.projekt.name || "Projekt", autor: `${app.absender.name} (${app.absender.firma})`,
    datum: new Date().toLocaleDateString("de-DE"), firma: app.absender.firma,
    auswahl: d.querySelector("#a-umfang").selectedOptions[0].textContent });
  const ausfuehren = async (name, f) => {
    const liste = auswahl();
    if (!liste.length) return fehler("Keine Durchbrüche in der Auswahl.");
    fehler("");
    abbruch = false;
    const knoepfe = d.querySelectorAll(".wahl button, .wahl-datei input");
    knoepfe.forEach((k) => { k.disabled = true; });
    d.querySelector("#a-stopp").hidden = false;
    try {
      await f(liste);
      zeigeHinweis(`${name}: ${liste.length} Durchbrüche ausgegeben.`);
      schliesseDialog();
    } catch (e) {
      console.error(e);
      fehler(e.message === "abgebrochen" ? "Abgebrochen." : `${name} fehlgeschlagen: ${e.message}`);
      melden("");
    } finally {
      knoepfe.forEach((k) => { k.disabled = false; });
      d.querySelector("#a-stopp").hidden = true;
    }
  };
  const bilderFuer = async (liste, mitPlan) => (d.querySelector("#a-bilder").checked
    ? bilderAufnehmen(liste.map((e) => e.id), mitPlan, melden, () => abbruch) : new Map());

  d.querySelector("#a-excel").onclick = () => ausfuehren("Excel", async (liste) => {
    const { excelListe } = await import("./berichte.js");
    const rollen = app.projekt.rollen.map((r) => r.name || r.id);
    herunterladen(`Durchbrueche_${datum}.xlsx`, excelListe(liste.map((e) => berichtEintrag(e.o)), rollen),
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  });
  d.querySelector("#a-pdf").onclick = () => ausfuehren("PDF", async (liste) => {
    const { pdfBericht } = await import("./berichte.js");
    const bilder = await bilderFuer(liste, true);
    melden("PDF wird erstellt …");
    const eintr = liste.map((e) => berichtEintrag(e.o));
    const daten = await pdfBericht(eintr, { ...info(), rollenUebersicht: rollenUebersicht(liste.map((e) => e.o)) }, bilder,
      (i, n) => melden(`PDF: Seite für Durchbruch ${i} / ${n} …`));
    herunterladen(`Pruefbericht_Durchbrueche_${datum}.pdf`, daten, "application/pdf");
  });
  d.querySelector("#a-bcf").onclick = () => ausfuehren("BCF", async (liste) => {
    const { bcfExport } = await import("./berichte.js");
    const bilder = await bilderFuer(liste, false);
    melden("BCF wird erstellt …");
    herunterladen(`Durchbrueche_${datum}.bcf`, await bcfExport(liste.map((e) => berichtEintrag(e.o)), info(), bilder), "application/octet-stream");
  });
  d.querySelector("#a-ifc").onclick = () => ausfuehren("IFC", async (liste) => {
    const { durchbruecheAlsIfc } = await import("./ifc_export.js");
    const geschosse = (app.viewer.ebenen || []).filter((g) => g.name && Number.isFinite(g.y))
      .map((g) => ({ name: g.name, hoehe_mm: Math.round(g.y * 1000 - app.viewer.versatz[2]) }));
    const text = await durchbruecheAlsIfc(liste.map((e) => ({ id: e.id, o: e.o, werte: pruefWerte(e.o) })),
      { projekt: app.projekt.name || "Projekt", firma: app.absender.firma, geschosse });
    herunterladen(`Durchbrueche_${datum}.ifc`, text, "application/x-step");
  });
}

/** BCF einlesen: Themen den Durchbrüchen zuordnen, neue Kommentare übernehmen, Status nur angehakt. */
async function bcfImportDialog(datei) {
  const d = dialog(`<h2>BCF einlesen</h2><p class="p-klein">${esc(datei.name)} wird gelesen …</p>`);
  const { bcfLesen, bcfStatusZuordnen, uuidAus } = await import("./berichte.js");
  let themen;
  try { themen = bcfLesen(await datei.arrayBuffer()); } catch (e) {
    d.innerHTML = `<h2>BCF einlesen</h2><div class="fehlermeldung">Keine lesbare BCF-Datei: ${esc(e.message)}</div>
      <div class="reihe"><button id="b-zu">Schließen</button></div>`;
    d.querySelector("#b-zu").onclick = schliesseDialog;
    return;
  }
  const z = app.zustand, p = app.projekt, rolle = app.absender.rolle;
  const objekte = [...z.objekte.values()].filter((o) => o.daten && !o.geloescht);
  const nachGuid = new Map(), nachIfc = new Map(), nachNummer = new Map();
  for (const o of objekte) {
    nachGuid.set(await uuidAus("thema|" + o.id), o.id);
    if (o.daten.ifc_guid) nachIfc.set(o.daten.ifc_guid, o.id);
    const n = String(o.daten.nummer ?? "");
    if (n) nachNummer.set(n, nachNummer.has(n) ? null : o.id);   // nur eindeutige Nummern
  }
  const zeilen = [];
  let ohne = 0;
  for (const t of themen) {
    const oid = t.labels.find((l) => l.startsWith("DBK:"))?.slice(4)
      || nachGuid.get(t.guid) || t.ifcGuids.map((g) => nachIfc.get(g)).find(Boolean)
      || t.titel.split(/[\s–:,]+/).map((w) => nachNummer.get(w)).find(Boolean);
    const o = oid && z.objekte.get(oid);
    if (!o) { ohne++; continue; }
    const bekannt = new Set();
    for (const e of o.verlauf) {
      bekannt.add(await uuidAus("kommentar|" + o.id + "|" + e.id));
      if (e.daten?.bcf_kommentar) bekannt.add(e.daten.bcf_kommentar);
    }
    const neue = t.kommentare.filter((k) => !bekannt.has(k.guid));
    // Nur vorschlagen, wenn sich der Status im BCF-Werkzeug geändert hat (unser Export schreibt den Gesamtstatus hinein)
    const gs = z.gesamtstatus(o.id);
    const wert = o.entfaellt || t.status === pruefWerte(o).Status ? null : bcfStatusZuordnen(t.status, p.status);
    const status = wert && wert !== gs.status && wert !== (gs.rollen[rolle]?.status || null) ? wert : null;
    if (neue.length || status) zeilen.push({ o, t, neue, status });
  }
  const rname = p.rollenName(rolle);
  d.innerHTML = `<h2>BCF einlesen</h2>
    <p class="p-klein"><b>${esc(datei.name)}</b>: ${themen.length} Themen, ${themen.length - ohne} einem Durchbruch zugeordnet${ohne ? `, ${ohne} ohne Treffer` : ""}.
      ${zeilen.length ? "" : "Nichts Neues zu übernehmen."}</p>
    ${zeilen.length ? `<div class="db-gruppen bcf-liste">${zeilen.map((z, i) => `<div class="bcf-zeile">
      <b>${esc(z.o.daten.nummer ?? z.o.id)}</b>
      ${z.neue.length ? `<label class="haken"><input type="checkbox" data-k="${i}" checked> ${z.neue.length} neue(r) Kommentar(e)</label>` : ""}
      ${z.status ? `<label class="haken" title="Wird als Ihre Entscheidung (${esc(rname)}) gespeichert"><input type="checkbox" data-s="${i}">
        Status „${esc(p.statusDef(z.status)?.name || z.status)}“ als ${esc(rname)} übernehmen <span class="p-klein">(BCF: ${esc(z.t.status)})</span></label>` : ""}
    </div>`).join("")}</div>
    <p class="p-klein">Kommentare werden mit Autor und Datum aus der BCF-Datei als Nachricht gespeichert. Status gelten als Ihre
      Entscheidung – bitte nur anhaken, was Sie selbst so entscheiden.</p>` : ""}
    <div id="b-fehler" class="fehlermeldung"></div>
    <div class="reihe"><button id="b-zu">${zeilen.length ? "Abbrechen" : "Schließen"}</button>${zeilen.length ? `<button id="b-ok">Übernehmen</button>` : ""}</div>`;
  d.querySelector("#b-zu").onclick = schliesseDialog;
  if (!zeilen.length) return;
  d.querySelector("#b-ok").onclick = async () => {
    d.querySelector("#b-ok").disabled = true;
    let k = 0, s = 0;
    try {
      for (const [i, zl] of zeilen.entries()) {
        if (d.querySelector(`[data-k="${i}"]`)?.checked) {
          for (const c of zl.neue) {
            const wann = c.datum ? datumZeit(c.datum) : "";
            await app.ablage.schreibe(app.absender, "nachricht", zl.o.id,
              { text: `[BCF · ${c.autor || "?"}${wann ? " · " + wann : ""}] ${c.text}`, bcf_kommentar: c.guid });
            k++;
          }
        }
        if (d.querySelector(`[data-s="${i}"]`)?.checked) {
          await app.ablage.schreibe(app.absender, "status", zl.o.id,
            { wert: zl.status, geometrie_hash: zl.o.geometrieHash, kommentar: `aus BCF (${zl.t.status})` });
          s++;
        }
      }
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      allesZeichnen();
      zeigeHinweis(`BCF übernommen: ${k} Kommentar(e), ${s} Status.`);
      schliesseDialog();
    } catch (e) {
      console.error(e);
      d.querySelector("#b-fehler").textContent = "Übernehmen fehlgeschlagen: " + e.message;
      d.querySelector("#b-ok").disabled = false;
    }
  };
}

// ---------------------------------------------------------------- Terminplan

/** Daten für den Terminplan: je Runde Fortschritt, je Pflichtrolle Prüfzeitraum und Stand. */
function terminDaten() {
  const z = app.zustand, p = app.projekt, heute = heuteIso();
  const objekte = [...z.objekte.values()];
  const runden = Object.entries(z.runden).map(([id, r]) => {
    const drin = objekte.filter((o) => o.runden.includes(id));
    const aktiv = drin.filter((o) => !o.entfaellt);
    const gss = new Map(aktiv.map((o) => [o.id, z.gesamtstatus(o.id)]));
    const rollenIds = new Set(Object.keys(r.rollenfristen || {}));
    for (const gs of gss.values()) for (const [rolle, x] of Object.entries(gs.rollen)) if (x.stufe === PFLICHT) rollenIds.add(rolle);
    const rollen = [...rollenIds].sort((a, b) => p.rollenName(a).localeCompare(p.rollenName(b), "de")).map((rolle) => {
      const pflicht = aktiv.filter((o) => gss.get(o.id).rollen[rolle]?.stufe === PFLICHT);
      const entschieden = pflicht.filter((o) => gss.get(o.id).rollen[rolle].status).length;
      const abgelehnt = pflicht.filter((o) => gss.get(o.id).rollen[rolle].wirkung === BLOCKIERT).length;
      const frist = r.rollenfristen?.[rolle] || r.frist || null;
      return { rolle, name: p.rollenName(rolle), frist, eigeneFrist: !!r.rollenfristen?.[rolle], gesamt: pflicht.length,
        entschieden, abgelehnt, ueberfaellig: !!frist && frist < heute && entschieden < pflicht.length };
    });
    const frei = aktiv.filter((o) => gss.get(o.id).wirkung === FREIGABE).length;
    const abgelehnt = aktiv.filter((o) => gss.get(o.id).wirkung === BLOCKIERT).length;
    return {
      id, name: r.name || id, stand: r.stand ?? "", firma: r.firma, person: r.person || "",
      start: String(r.eingereicht || r.gestartet || heute).slice(0, 10), frist: r.frist || null,
      anzahl: drin.length, frei, abgelehnt, entfallen: drin.length - aktiv.length, rollen,
      erledigt: aktiv.length > 0 && frei === aktiv.length, ueberfaellig: rollen.some((x) => x.ueberfaellig),
    };
  }).sort((a, b) => a.start.localeCompare(b.start) || a.name.localeCompare(b.name, "de"));
  const meilensteine = Object.values(z.meilensteine).sort((a, b) => a.datum.localeCompare(b.datum));
  return { heute, runden, meilensteine };
}

async function terminplanZeichnen() {
  if ($("terminplan").hidden) return;
  if ($("tp-inhalt").contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;   // Datum wird gerade gewählt
  const { terminplanZeichnen: zeichne, MASSSTAB } = await import("./terminplan.js");
  const m = ansichtEinstellungen().tpMassstab || "wochen";
  for (const b of $("tp-massstab").querySelectorAll("[data-m]")) b.classList.toggle("an", b.dataset.m === m);
  zeichne($("tp-inhalt"), terminDaten(), {
    runde: (runde) => terminFilterSetzen({ runde }),
    rolle: (runde, rolle) => terminFilterSetzen({ runde, rolle }),
    frist: (runde, rolle, datum) => schreibeTermin(rolle ? { typ: "rollenfrist", runde, rolle, datum } : { typ: "rundenfrist", runde, datum }),
    meilenstein: (id) => meilensteinDialog(id),
  }, MASSSTAB[m]);
}

async function schreibeTermin(daten) {
  try {
    await app.ablage.schreibe(app.absender, "termin", null, daten);
    app.zustand = berechne(app.ablage.alle(), app.projekt);
    allesZeichnen();
  } catch (e) {
    console.error(e);
    zeigeHinweis("Termin nicht gespeichert: " + e.message);
  }
}

function meilensteinDialog(id) {
  const m = id ? app.zustand.meilensteine[id] : null;
  const d = dialog(`<h2>${m ? "Meilenstein ändern" : "Neuer Meilenstein"}</h2>
    <label>Name<input id="ms-name" value="${esc(m?.name || "")}" placeholder="z. B. Rohbau EG fertig"></label>
    <label>Datum<input id="ms-datum" type="date" value="${m?.datum || heuteIso()}"></label>
    ${m ? `<p class="p-klein">Gesetzt von ${esc(m.firma)}. Jede Rolle darf Meilensteine ändern.</p>` : ""}
    <div id="ms-fehler" class="fehlermeldung"></div>
    <div class="reihe">${m ? `<button id="ms-weg" style="margin-right:auto">Entfernen</button>` : ""}<button id="ms-abbrechen">Abbrechen</button><button id="ms-ok">Speichern</button></div>`);
  d.querySelector("#ms-abbrechen").onclick = schliesseDialog;
  if (m) d.querySelector("#ms-weg").onclick = async () => { schliesseDialog(); await schreibeTermin({ typ: "meilenstein", id, datum: null }); };
  d.querySelector("#ms-ok").onclick = async () => {
    const name = d.querySelector("#ms-name").value.trim(), datum = d.querySelector("#ms-datum").value;
    if (!name || !datum) { d.querySelector("#ms-fehler").textContent = "Bitte Name und Datum angeben."; return; }
    schliesseDialog();
    await schreibeTermin({ typ: "meilenstein", id: id || crypto.randomUUID().slice(0, 8), name, datum });
  };
}

/** Klick im Terminplan: Liste rechts auf diese Runde (und Rolle) beschränken. */
function terminFilterSetzen(f) {
  app.terminFilter = f;
  if (f) $("filter-ich").checked = false;
  allesZeichnen();
}

function terminFilterZeigen() {
  const f = app.terminFilter, el = $("termin-filter");
  const r = f && app.zustand.runden[f.runde];
  if (f && !r) app.terminFilter = null;
  el.hidden = !app.terminFilter;
  if (!app.terminFilter) return;
  el.innerHTML = `<span>${esc(r.name || f.runde)}${f.rolle ? ` · noch offen für ${esc(app.projekt.rollenName(f.rolle))}` : ""}</span>
    <button title="Terminfilter aufheben">✕</button>`;
  el.querySelector("button").onclick = () => terminFilterSetzen(null);
}

async function terminplanExcel() {
  const { tabelleExcel } = await import("./berichte.js");
  const d = terminDaten(), de = (x) => (x ? new Date(x).toLocaleDateString("de-DE") : "");
  const zeilen = [];
  for (const m of d.meilensteine) zeilen.push(["Meilenstein", m.name, "", "", "", de(m.datum), null, null, null, null, ""]);
  for (const r of d.runden) {
    const n = r.anzahl - r.entfallen;
    zeilen.push(["Runde", r.name, r.stand, "", de(r.start), de(r.frist), n, r.frei, r.abgelehnt, n ? Math.round((r.frei / n) * 100) : null,
      { v: r.erledigt ? "erledigt" : r.ueberfaellig ? "überfällig" : "offen", wirkung: r.erledigt ? "freigabe" : r.ueberfaellig ? "blockiert" : "offen" }]);
    for (const x of r.rollen) {
      const fertig = x.gesamt && x.entschieden === x.gesamt;
      zeilen.push(["Rolle", r.name, r.stand, x.name + (x.eigeneFrist ? "" : " (Frist der Runde)"), de(r.start), de(x.frist), x.gesamt, x.entschieden, x.abgelehnt,
        x.gesamt ? Math.round((x.entschieden / x.gesamt) * 100) : null,
        { v: fertig ? "erledigt" : x.ueberfaellig ? "überfällig" : "offen", wirkung: fertig ? "freigabe" : x.ueberfaellig ? "blockiert" : "offen" }]);
    }
  }
  const kopf = ["Art", "Runde / Meilenstein", "Stand", "Rolle", "Start", "Frist", "Durchbrüche", "entschieden / frei", "abgelehnt", "Fortschritt %", "Stand der Prüfung"];
  herunterladen(`Terminplan_${heuteIso()}.xlsx`, tabelleExcel("Terminplan", kopf, zeilen, [12, 26, 18, 24, 11, 11, 11, 15, 10, 12, 16]),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
}

// ---------------------------------------------------------------- Zeichnen

function allesZeichnen() {
  terminFilterZeigen();
  terminplanZeichnen();
  inhalteZeichnen();
  const aus = staendeAus();
  const alle = eintraege().filter((e) => !aus.has(e.o.stand || OHNE_STAND));
  const sichtbar = gefiltert(alle);
  const ids = new Set(sichtbar.map((e) => e.id));
  if (app.auswahl && !app.zustand.objekte.has(app.auswahl)) app.auswahl = null;
  if (app.auswahl) ids.add(app.auswahl);   // Auswahl bleibt sichtbar, auch wenn der Filter sie ausblendet

  const zahl = (f) => alle.filter((e) => !e.o.entfaellt && f(e)).length;
  const entfallen = alle.filter((e) => e.o.entfaellt).length;
  $("kennzahlen").innerHTML = [
    ["", "In Prüfung", zahl((e) => e.gs.wirkung === OFFEN), "Alle Durchbrüche in Prüfung"],
    ["#ich", "Für mich", zahl((e) => e.wartet), "Hier müssen Sie als Nächstes etwas tun"],
    [BLOCKIERT, "Abgelehnt", zahl((e) => e.gs.wirkung === BLOCKIERT), "Abgelehnt – Nacharbeit oder Klärung nötig"],
    [FREIGABE, "Frei", zahl((e) => e.gs.wirkung === FREIGABE), "Von allen Pflichtrollen freigegeben"],
  ].map(([f, n, z, t]) => `<button data-filter="${f}" title="${t}"><b>${z}</b><span>${n}</span></button>`).join("");
  $("kennzahlen").querySelectorAll("button").forEach((b) => b.onclick = () => {
    const f = b.dataset.filter;
    $("filter-ich").checked = f === "#ich";
    $("filter-status").value = f === "#ich" ? "" : (f || OFFEN);
    allesZeichnen();
  });

  $("liste").innerHTML = (entfallen ? `<div class="hinweis-zeile">${entfallen} Durchbr${entfallen === 1 ? "uch entfällt" : "üche entfallen"} in der letzten Runde – nur noch zur Info, beim nächsten Einreichen weg.</div>` : "") +
    (sichtbar.length ? sichtbar.map((e) => `
    <div class="eintrag ${e.id === app.auswahl ? "aktiv" : ""} ${e.o.entfaellt ? "entfaellt" : ""}" data-id="${esc(e.id)}">
      <span class="nr">${esc(e.o.daten.nummer)}</span>
      ${e.o.entfaellt ? `<span class="pill grau" title="Fehlt in der letzten Einreichung – nicht mehr prüfbar">entfällt</span>`
        : `<span class="pill ${e.gs.wirkung}">${esc(statusName(e.gs))}</span>`}
      ${EINREICHUNG[e.o.einreichung] ? `<span class="marke" title="Bei der letzten Einreichung des Stands">${EINREICHUNG[e.o.einreichung]}</span>` : ""}
      ${ueberfaellig(e.o, e.gs) ? `<span class="marke rot" title="Frist überschritten: ${esc(ueberfaelligeRollen(e.o, e.gs)
        .map((r) => `${app.projekt.rollenName(r)} (${new Date(fristVon(e.o, r)).toLocaleDateString("de-DE")})`).join(", "))}">überfällig</span>` : ""}
      <span class="info">${esc([e.o.daten.ebene, wirtText(e.o.daten), e.o.daten.groesse].filter(Boolean).join(" · "))}
        · ${e.gs.pflicht_erfuellt}/${e.gs.pflicht_gesamt}</span>
    </div>`).join("")
    : `<div class="leer">${!app.zustand.objekte.size
      ? "Noch keine Durchbrüche eingereicht. In Revit: DBK → Prüfset, dann Einreichen."
      : $("filter-ich").checked ? "Nichts zu tun – alles erledigt." : "Keine Durchbrüche für diesen Filter."}</div>`);
  $("liste").querySelectorAll(".eintrag").forEach((el) => el.onclick = (ev) => {
    if (ev.ctrlKey || ev.metaKey) mehrfachUmschalten(el.dataset.id);
    else { if (app.mehrfach.size) app.mehrfach.clear(); waehle(el.dataset.id, true); }
  });
  for (const id of [...app.mehrfach]) if (!app.zustand.objekte.has(id)) app.mehrfach.delete(id);

  app.viewer.setzeObjekte(alle.map((e) => ({ id: e.id, daten: e.o.daten, wirkung: e.o.entfaellt ? "entfaellt" : e.gs.wirkung,
    sichtbar: ids.has(e.id), farbe: objektFarbe(e.o) })));
  legendeZeichnen();
  app.viewer.waehle(app.auswahl);
  mehrfachZeigen();
  detailZeichnen();
}

const AUSWAHL_RAND_M = 2.0;   // Schnittbox um den gewählten Durchbruch

/** Klick auf einen Durchbruch: Schnittbox mit 2 m Abstand darum (abschaltbar unter „Schnitte“). */
function auswahlBox(id) {
  const v = app.viewer;
  if (id && ansichtEinstellungen().autoBox !== false && app.viewer.meshes.has(id)) {
    if (!app.auswahlBox) {
      schnittMerken();
      v.ebeneSetzen(null);
      schnittDaten({ aktiv: null });
      schnitteZeichnen();
    }
    v.schnittboxUm(id, AUSWAHL_RAND_M);
    app.auswahlBox = true;
  } else if (!id && app.auswahlBox) {
    v.schnittboxAus();
    app.auswahlBox = false;
  }
}

/** Röntgen ein/aus – gemerkt im Browser. */
async function roentgen(an) {
  ansichtEinstellungen({ roentgen: an });
  $("wk-roentgen").classList.toggle("an", an);
  const roe = document.querySelector("#p-roentgen");
  if (roe) roe.checked = an;
  await app.viewer.roentgen(an);
}

/** Messen: immer zwei Punkte → Strecke. Läuft weiter, bis der Knopf erneut gedrückt (Messungen löschen) oder Esc. */
async function messenUmschalten() {
  const v = app.viewer, knopf = $("wk-messen");
  if (app.misst) {
    app.misst = false;
    knopf.classList.remove("an");
    v.messungenWeg();
    if (v._werkzeug === "punkt") { const f = v._punktFertig; v._punktFertig = null; v._werkzeug = null; v.container.classList.remove("werkzeug-aktiv"); f?.(null); }
    hinweisModus();
    return;
  }
  app.misst = true;
  knopf.classList.add("an");
  while (app.misst) {
    zeigeHinweis("Messen: ersten Punkt anklicken (rastet auf Ecken ein) – Esc beendet");
    $("viewer").focus();
    const a = await v.punktWaehlen(true);
    if (!a || !app.misst) break;
    v.punktMarke(a.punkt);
    zeigeHinweis("Messen: zweiten Punkt anklicken – Esc beendet");
    const b = await v.punktWaehlen(true);
    v.punktMarkenWeg();
    if (!b || !app.misst) break;
    v.messungHinzu(a.punkt, b.punkt);
  }
  v.punktMarkenWeg();
  app.misst = false;
  knopf.classList.toggle("an", false);
  zeigeHinweis(v.messungen?.length ? "Messungen bleiben stehen – „Messen“ zweimal klicken löscht sie." : "");
  setTimeout(hinweisModus, 3000);
}

function waehle(id, fokus) {
  if (id && app.bauteil) { app.bauteil = null; app.viewer.bauteilWaehlen(null); }
  app.auswahl = id;
  app.viewer.waehle(id, fokus);
  auswahlBox(id);
  document.querySelectorAll(".eintrag").forEach((el) => el.classList.toggle("aktiv", el.dataset.id === id));
  const el = document.querySelector(`.eintrag[data-id="${CSS.escape(id || "")}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
  detailZeichnen();
}

/** Strg-Klick in Liste oder 3D: Durchbruch zur Sammelauswahl hinzufügen bzw. herausnehmen. */
function mehrfachUmschalten(id) {
  const m = app.mehrfach;
  if (!m.size && app.auswahl && app.auswahl !== id) m.add(app.auswahl);
  m.has(id) ? m.delete(id) : m.add(id);
  if (m.size === 1) { const einzel = [...m][0]; m.clear(); waehle(einzel, false); return; }
  if (!m.size) { waehle(null); return; }
  app.auswahl = null;
  app.viewer.waehle(null);
  mehrfachZeigen();
  detailZeichnen();
}

function mehrfachZeigen() {
  document.querySelectorAll(".eintrag").forEach((el) => el.classList.toggle("mehrfach", app.mehrfach.has(el.dataset.id)));
  app.viewer.mehrfachMarkieren(app.mehrfach);
}

function mehrfachAufheben() {
  app.mehrfach.clear();
  mehrfachZeigen();
  detailZeichnen();
}

/** Sammelprüfung: dieselbe Entscheidung bzw. derselbe Kommentar für alle ausgewählten Durchbrüche – eine Datei. */
function sammelZeichnen(d) {
  const p = app.projekt, a = app.absender;
  const ids = [...app.mehrfach].filter((id) => app.zustand.objekte.has(id));
  const objekte = ids.map((id) => app.zustand.objekte.get(id));
  const pruefbar = objekte.filter((o) => !o.entfaellt);
  const meineStufe = pruefbar.some((o) => app.zustand.gesamtstatus(o.id).rollen[a.rolle]?.stufe);
  const weitere = p.status.filter((s) => !["freigegeben", "abgelehnt"].includes(s.id));
  const nummern = objekte.map((o) => o.daten.nummer);
  d.innerHTML = `
    <div class="detail-kopf"><h2>${ids.length} ausgewählt</h2><button id="s-weg" title="Auswahl aufheben">Aufheben</button></div>
    <div class="meta">${esc(nummern.slice(0, 14).join(", "))}${nummern.length > 14 ? ` … und ${nummern.length - 14} weitere` : ""}
      ${pruefbar.length < objekte.length ? `<br>${objekte.length - pruefbar.length} entfallene werden übersprungen.` : ""}</div>
    <p class="p-klein">Jeder Durchbruch bekommt seine eigene Entscheidung mit diesem Kommentar – wie eine Einzelprüfung.
      Strg-Klick in Liste oder 3D nimmt weitere hinzu oder heraus.</p>
    <div class="eingabe">
      <textarea id="k-text" placeholder="Gemeinsamer Kommentar (Pflicht beim Ablehnen)"></textarea>
      <div class="reihe">
        ${meineStufe ? `<button id="s-frei" class="ja">Alle freigeben</button><button id="s-ab" class="nein">Alle ablehnen</button>
        ${weitere.length ? `<select id="s-weitere"><option value="">Weitere …</option>${weitere.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")}</select>` : ""}` : ""}
        <button id="s-senden" title="Nur Kommentar an alle, ohne Entscheidung">Kommentar senden</button>
      </div>
      <div id="k-fehler" class="fehlermeldung"></div>
    </div>`;
  const text = () => $("k-text").value.trim();
  const fehler = (m) => { $("k-fehler").textContent = m; };
  const senden = async (wert) => {
    if (!pruefbar.length) return fehler("Keiner der ausgewählten Durchbrüche ist prüfbar.");
    if (wert === "abgelehnt" && !text()) return fehler("Bitte einen Grund für die Ablehnung angeben.");
    if (!wert && !text()) return fehler("Bitte zuerst einen Kommentar schreiben.");
    await schreibe("sammel", null, { objekte: Object.fromEntries(pruefbar.map((o) => [o.id, o.geometrieHash])),
      wert: wert || null, kommentar: text() || null });
    zeigeHinweis(`${pruefbar.length} Durchbrüche ${wert ? "entschieden" : "kommentiert"}.`);
    mehrfachAufheben();
  };
  $("s-weg").onclick = mehrfachAufheben;
  if (meineStufe) {
    $("s-frei").onclick = () => senden("freigegeben");
    $("s-ab").onclick = () => senden("abgelehnt");
    if ($("s-weitere")) $("s-weitere").onchange = (e) => e.target.value && senden(e.target.value);
  }
  $("s-senden").onclick = () => senden(null);
  $("k-text").oninput = () => fehler("");
}

function detailZeichnen() {
  const d = $("detail");
  if (app.mehrfach.size > 1) return sammelZeichnen(d);
  const o = app.auswahl && app.zustand.objekte.get(app.auswahl);
  if (!o) {
    if (app.bauteil) return bauteilZeichnen(d, app.bauteil);
    d.innerHTML = `<div class="leer">Durchbruch in der Liste oder im Modell anklicken.<br><br>
      Ein Klick auf ein anderes Bauteil zeigt dessen Eigenschaften.</div>`;
    return;
  }
  const gs = app.zustand.gesamtstatus(o.id), od = o.daten, a = app.absender, p = app.projekt;
  const meineStufe = gs.rollen[a.rolle]?.stufe;
  const istBesitzer = o.besitzer === a.firma;
  const rollen = Object.entries(gs.rollen).filter(([, r]) => r.stufe || r.status);
  const weitere = p.status.filter((s) => !["freigegeben", "abgelehnt"].includes(s.id));

  d.innerHTML = `
    <div class="detail-kopf"><h2>${esc(od.nummer)}</h2><span class="pill ${gs.wirkung}">${esc(statusName(gs))}</span></div>
    <div class="meta">${esc([od.ebene, wirtText(od), (od.gewerke || []).join(", ")].filter(Boolean).join(" · "))}<br>
      <b>${esc(masseText(od))}</b>${od.revit_modell ? `<br><span title="Revit-Modell, aus dem der Durchbruch stammt">${esc(od.revit_modell)}</span>` : ""}<br>
      <span title="Firma, die den Durchbruch eingereicht hat">${esc(o.besitzer)}</span> · Runde ${esc(o.runden.map((r) => app.zustand.runden[r]?.name || r).join(", ") || "–")}
      ${fristVon(o) ? ` · <span class="${ueberfaellig(o, gs) ? "rot" : ""}">Frist ${esc(new Date(fristVon(o)).toLocaleDateString("de-DE"))}${ueberfaellig(o, gs) ? " – überfällig" : ""}</span>` : ""}</div>
    <div class="knoepfe">
      <button id="k-zoom" title="Im Modell heranzoomen">Zeigen</button>
      <button id="k-box" title="Schnittbox um diesen Durchbruch">Schnittbox</button>
    </div>
    <div class="abschnitt">Freigaben</div>
    <div class="rollen">${rollen.map(([id, r]) => `
      <div><span>${esc(p.rollenName(id))} <span class="stufe">${r.stufe === PFLICHT ? "Pflicht" : r.stufe === "info" ? "Info" : ""}</span></span>
      <span class="pill ${r.wirkung || "grau"}" title="${r.veraltet ? "Frühere Entscheidung gilt nicht mehr – Geometrie wurde geändert" : ""}">${
        esc(r.status ? (p.statusDef(r.status)?.name || r.status) : r.veraltet ? "neu prüfen" : "offen")}</span></div>`).join("")}</div>
    <div class="abschnitt">Verlauf</div>
    <div class="verlauf">${o.verlauf.map(verlaufZeile).join("")}</div>
    <div class="eingabe">
      <textarea id="k-text" placeholder="${meineStufe ? "Kommentar (optional bei Freigabe)" : "Nachricht schreiben"}"></textarea>
      <div class="reihe">
        ${o.entfaellt ? `<span class="p-klein">Entfällt – fehlt in der letzten Einreichung, nicht mehr prüfbar.</span>` : ""}
        ${meineStufe && !o.entfaellt ? `<button id="k-frei" class="ja" title="Für Ihre Rolle freigeben">Freigeben</button>
        <button id="k-ab" class="nein" title="Ablehnen – bitte Grund angeben">Ablehnen</button>
        ${weitere.length ? `<select id="k-weitere" title="Weiterer Status"><option value="">Weitere …</option>${weitere.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")}</select>` : ""}` : ""}
        <button id="k-senden" title="Nur Nachricht senden">Senden</button>
        ${istBesitzer && gs.wirkung === BLOCKIERT ? `<button id="k-erneut" title="Unverändert erneut zur Prüfung einreichen (z. B. nach Klärung im Chat)">Erneut einreichen</button>` : ""}
      </div>
      <div id="k-fehler" class="fehlermeldung"></div>
    </div>`;

  $("k-zoom").onclick = () => app.viewer.fokus(o.id);
  $("k-box").onclick = () => { app.viewer.schnittboxUm(o.id, AUSWAHL_RAND_M); app.auswahlBox = true; };
  const text = () => $("k-text").value.trim();
  const fehler = (m) => { $("k-fehler").textContent = m; };
  const entscheide = async (wert) => {
    if (wert === "abgelehnt" && !text()) return fehler("Bitte einen Grund für die Ablehnung angeben.");
    const kontext = Object.fromEntries(Object.entries(app.zustand.modelle).map(([m, v]) => [m, v.aktuell.hash]));
    await schreibe("status", o.id, { wert, geometrie_hash: o.geometrieHash, kommentar: text() || null, kontext });
  };
  if (meineStufe) {
    $("k-frei").onclick = () => entscheide("freigegeben");
    $("k-ab").onclick = () => entscheide("abgelehnt");
    if ($("k-weitere")) $("k-weitere").onchange = (e) => e.target.value && entscheide(e.target.value);
  }
  $("k-senden").onclick = () => text() ? schreibe("nachricht", o.id, { text: text() }) : fehler("Bitte zuerst eine Nachricht schreiben.");
  if ($("k-erneut")) $("k-erneut").onclick = () => schreibe("eingereicht", o.id, { objekt: o.daten, runde: o.runden.at(-1) || null });
  $("k-text").oninput = () => fehler("");
  const v = d.querySelector(".verlauf");
  v.lastElementChild?.scrollIntoView({ block: "nearest" });
}

/** Eigenschaften eines Modellbauteils (aus Fragments). */
async function bauteilZeichnen(d, auswahl) {
  if (auswahl.fbx) {
    const f = app.viewer.fbxDaten(auswahl);
    d.innerHTML = `<div class="detail-kopf"><h2>${esc(f.titel)}</h2><span class="pill grau">Modell ${esc(auswahl.modelId)}</span></div>
      <div class="eigenschaften">${f.zeilen.map(([n, v]) => `<div class="eig"><span>${esc(n)}</span><span>${esc(v)}</span></div>`).join("")}</div>
      <p class="leer">Eigenschaften aus Revit (FBX-Export). Volle IFC-Eigenschaften gibt es, wenn das Modell als IFC veröffentlicht wird.</p>
      <div class="knoepfe" style="margin-top:10px"><button id="b-box">Schnittbox</button><button id="b-weg">Auswahl aufheben</button></div>`;
    $("b-weg").onclick = () => app.viewer.bauteilWaehlen(null);
    $("b-box").onclick = () => app.viewer.schnittboxUm(null, AUSWAHL_RAND_M);
    return;
  }
  d.innerHTML = `<div class="leer">Eigenschaften werden geladen …</div>`;
  let daten;
  try { daten = await app.viewer.bauteilDaten(auswahl); } catch (e) { d.innerHTML = `<div class="leer">Eigenschaften nicht lesbar: ${esc(e.message)}</div>`; return; }
  if (app.bauteil !== auswahl) return;   // inzwischen etwas anderes gewählt
  const w = (x) => (x && typeof x === "object" && "value" in x ? x.value : x);
  const klasse = w(daten._category) || "";
  const geschoss = (daten.ContainedInStructure || []).map((s) => w(s.Name)).filter(Boolean).join(", ");
  const kopf = [
    ["Modell", auswahl.modelId], ["Klasse", `${klassenName(klasse)} (${klasse})`], ["Geschoss", geschoss],
    ["Typ", w(daten.ObjectType)], ["Kennzeichen", w(daten.Tag)], ["GlobalId", w(daten._guid) || w(daten.GlobalId)],
  ].filter(([, v]) => v);
  const saetze = (daten.IsDefinedBy || []).map((s) => {
    const eintraege = (s.HasProperties || s.Quantities || []).map((p) => {
      const wert = w(p.NominalValue) ?? w(p.LengthValue) ?? w(p.AreaValue) ?? w(p.VolumeValue) ?? w(p.CountValue) ?? w(p.WeightValue);
      return [w(p.Name), typeof wert === "number" ? Math.round(wert * 1000) / 1000 : wert];
    }).filter(([n, v]) => n && v !== undefined && v !== null && v !== "");
    return { name: w(s.Name) || "Eigenschaften", eintraege };
  }).filter((s) => s.eintraege.length);
  const zeilen = (liste) => liste.map(([n, v]) => `<div class="eig"><span>${esc(n)}</span><span>${esc(v)}</span></div>`).join("");
  d.innerHTML = `
    <div class="detail-kopf"><h2>${esc(w(daten.Name) || "Bauteil")}</h2><span class="pill grau">Modell ${esc(auswahl.modelId)}</span></div>
    <div class="eigenschaften">${zeilen(kopf)}</div>
    ${saetze.map((s, i) => `<details class="satz" ${i === 0 ? "open" : ""}><summary>${esc(s.name)} <span>${s.eintraege.length}</span></summary>
      <div class="eigenschaften">${zeilen(s.eintraege)}</div></details>`).join("") || `<div class="leer">Keine Eigenschaftssätze im IFC.</div>`}
    <div class="knoepfe" style="margin-top:10px"><button id="b-weg" title="Auswahl aufheben">Auswahl aufheben</button></div>`;
  $("b-weg").onclick = () => app.viewer.bauteilWaehlen(null);
}

function verlaufZeile(e) {
  const eigen = e.firma === app.absender.firma && e.name === app.absender.name;
  const wer = `${esc(e.name)} · ${esc(app.projekt.rollenName(e.rolle))} · ${zeit(e.zeit)}`;
  if (e.art === "nachricht") {
    return `<div class="blase ${eigen ? "eigen" : ""}">${esc(e.daten.text)}</div><div class="wer ${eigen ? "eigen" : ""}">${wer}</div>`;
  }
  let pill = "grau", text = e.art;
  if (e.art === "status") {
    const w = app.projekt.wirkung(e.daten.wert);
    pill = w; text = `${app.projekt.statusDef(e.daten.wert)?.name || e.daten.wert}`;
  } else if (e.art === "eingereicht") { pill = OFFEN; text = "eingereicht"; }
  else if (e.art === "geaendert") { text = "geändert"; }
  const zeile = `<div class="ereignis"><span class="pill ${pill}">${esc(text)}</span> <span class="wer">${wer}</span></div>`;
  return e.daten.kommentar
    ? zeile + `<div class="blase ${eigen ? "eigen" : ""}">${esc(e.daten.kommentar)}</div>`
    : zeile;
}

async function schreibe(art, objekt, daten) {
  try {
    await app.ablage.schreibe(app.absender, art, objekt, daten);
    app.zustand = berechne(app.ablage.alle(), app.projekt);
    allesZeichnen();
  } catch (e) {
    console.error(e);
    const f = $("k-fehler");
    if (f) f.textContent = "Speichern fehlgeschlagen: " + e.message;
  }
}

// ---------------------------------------------------------------- Nachladen (nahezu live)

let laedt = false;
async function nachladen() {
  if (laedt || document.hidden) return;
  laedt = true;
  try {
    const neu = await app.ablage.ladeNeue();
    if (neu.length) {
      const text = document.activeElement?.id === "k-text" ? $("k-text").value : null;
      app.zustand = berechne(app.ablage.alle(), app.projekt);
      if (neu.some((e) => e.art === "modell_veroeffentlicht")) await modelleLaden();
      if (neu.some((e) => e.art === "modell_entfernt")) await modelleAbgleichen();
      if (neu.some((e) => e.art === "modell_ausrichtung")) {
        for (const id of app.geladeneModelle.keys()) app.viewer.ausrichten(id, ausrichtungVon(id));
      }
      allesZeichnen();
      if (text !== null && $("k-text")) { $("k-text").value = text; $("k-text").focus(); }
    }
    app.abgleichFehler = null;
  } catch (e) {
    console.warn("Nachladen fehlgeschlagen", e);
    app.abgleichFehler = e.message || String(e);
  } finally {
    laedt = false;
    abgleichZeigen();
  }
}

// ---------------------------------------------------------------- Abgleich mit dem Projektordner

const ABGLEICH_ALT_MS = 60000;   // länger nichts gelesen → gelb

/** Zustand des Abgleichs: ok / warten (Lücken, halbe Dateien, lange her) / fehler. */
function abgleichStand() {
  const a = app.ablage.abgleich();
  const luecken = a.firmen.filter((f) => f.fehlend.length);
  const alt = !a.zuletzt || Date.now() - Date.parse(a.zuletzt) > ABGLEICH_ALT_MS;
  const stufe = app.abgleichFehler ? "fehler" : luecken.length || a.unvollstaendig.length || alt ? "warten" : "ok";
  return { a, luecken, alt, stufe };
}

function abgleichZeigen() {
  const k = $("abgleich");
  if (!k || !app.ablage) return;
  const { a, luecken, stufe } = abgleichStand();
  const uhr = a.zuletzt ? new Date(a.zuletzt).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "–";
  const fehlend = luecken.reduce((s, f) => s + f.fehlend.length, 0) + a.unvollstaendig.length;
  k.className = `abgleich ${stufe}`;
  k.querySelector("span").textContent = stufe === "fehler" ? "Ordner nicht erreichbar"
    : fehlend ? `${fehlend} Eintr. unterwegs` : `abgeglichen ${uhr}`;
  k.title = stufe === "fehler" ? `Lesen fehlgeschlagen: ${app.abgleichFehler}`
    : fehlend ? `${fehlend} Einträge sind noch nicht vollständig angekommen (Synchronisierung läuft) – klicken für Details`
      : `Zuletzt abgeglichen ${uhr} – alle Einträge vollständig. Klicken für Details`;
}

function abgleichDialog() {
  const { a, stufe } = abgleichStand();
  const de = (iso) => (iso ? new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "–");
  const bereiche = (liste) => {   // [3,4,5,9] → "3–5, 9"
    const teile = [];
    for (let i = 0; i < liste.length; i++) {
      let j = i;
      while (j + 1 < liste.length && liste[j + 1] === liste[j] + 1) j++;
      teile.push(i === j ? `${liste[i]}` : `${liste[i]}–${liste[j]}`);
      i = j;
    }
    return teile.join(", ");
  };
  const d = dialog(`<h2>Abgleich mit dem Projektordner</h2>
    <p class="p-klein">Ordner: <b>${esc(app.ablage.zugang.name)}</b> · zuletzt gelesen ${de(a.zuletzt)} · alle ${NACHLADEN_MS / 1000} s</p>
    ${stufe === "fehler" ? `<div class="fehlermeldung">Der Ordner ist gerade nicht lesbar: ${esc(app.abgleichFehler)}</div>` : ""}
    <table class="abgleich-tabelle"><thead><tr><th>Firma</th><th>Einträge</th><th>neuester</th><th>noch unterwegs</th></tr></thead>
    <tbody>${a.firmen.map((f) => `<tr class="${f.fehlend.length ? "warten" : ""}"><td>${esc(f.firma)}${f.firma === app.absender.firma ? " (Sie)" : ""}</td>
      <td>${f.anzahl}</td><td>${de(f.letzte)}</td>
      <td>${f.fehlend.length ? `${f.fehlend.length} (Nr. ${esc(bereiche(f.fehlend))})` : "–"}</td></tr>`).join("")}</tbody></table>
    ${a.unvollstaendig.length ? `<p class="p-klein">${a.unvollstaendig.length} Datei(en) sind noch nicht vollständig lesbar und werden beim nächsten Abgleich erneut versucht.</p>` : ""}
    <div class="abgleich-hilfe p-klein">
      <b>„noch unterwegs“</b>: Jede Firma nummeriert ihre Einträge fortlaufend. Fehlt eine Nummer, ist die Datei hier noch nicht
      angekommen – meist synchronisiert OneDrive/SharePoint noch. Bleibt es dabei:
      <ul><li>OneDrive-Symbol in der Taskleiste: Synchronisierung angehalten oder Fehler?</li>
      <li>Projektordner im Explorer: Rechtsklick › <i>Immer auf diesem Gerät beibehalten</i>.</li>
      <li>Bei der betreffenden Firma nachfragen, ob ihr OneDrive synchronisiert.</li></ul>
      Eigene Einträge sind sofort gespeichert; ob OneDrive sie schon hochgeladen hat, zeigt das OneDrive-Symbol.
    </div>
    <div class="reihe"><button id="ab-jetzt">Jetzt abgleichen</button><button id="ab-zu">Schließen</button></div>`);
  d.querySelector("#ab-zu").onclick = schliesseDialog;
  d.querySelector("#ab-jetzt").onclick = async () => { await nachladen(); abgleichDialog(); };
}

// ---------------------------------------------------------------- Bedienelemente

function bedienelemente() {
  const modus = async (m) => {
    $("modus-3d").classList.toggle("an", m === "3d");
    $("modus-plan").classList.toggle("an", m === "plan");
    $("modus-termine").classList.toggle("an", m === "termine");
    $("terminplan").hidden = m !== "termine";
    if (m === "termine") { terminplanZeichnen(); return; }
    await app.viewer.setzeModus(m);
    if (m === "plan" && $("geschoss").value !== (app.viewer.geschoss || "")) {
      $("geschoss").value = app.viewer.geschoss || "";
      allesZeichnen();
    }
    hinweisModus();
  };
  $("modus-3d").onclick = () => modus("3d");
  $("modus-plan").onclick = () => modus("plan");
  $("modus-termine").onclick = () => modus("termine");
  for (const b of $("tp-massstab").querySelectorAll("[data-m]")) {
    b.onclick = () => { ansichtEinstellungen({ tpMassstab: b.dataset.m }); delete $("tp-inhalt").dataset.gescrollt; terminplanZeichnen(); };
  }
  $("tp-heute").onclick = () => { delete $("tp-inhalt").dataset.gescrollt; terminplanZeichnen(); };
  $("tp-excel").onclick = () => terminplanExcel().catch((e) => zeigeHinweis("Excel fehlgeschlagen: " + e.message));
  $("geschoss").onchange = async () => { await app.viewer.setzeGeschoss($("geschoss").value); allesZeichnen(); hinweisModus(); };
  const neuerSchnitt = () => {
    schnittMerken();
    app.auswahlBox = false;
    app.viewer.schnittEbeneSetzen();
    zeigeHinweis("Neuer Schnitt: auf eine Fläche klicken (Esc bricht ab)");
    $("viewer").focus();
  };
  const neueBox = () => {
    schnittMerken();
    app.auswahlBox = false;
    app.viewer.ebeneSetzen(null);
    app.viewer.schnittboxUm(app.auswahl, AUSWAHL_RAND_M);
    const b = app.viewer.box;
    const s = schnittNeu("box", { box: { min: b.min.toArray(), max: b.max.toArray() } }, false);
    app.offenerSchnitt = s.id;
    schnitteZeichnen();
  };
  $("sp-ebene").onclick = neuerSchnitt;
  $("sp-box").onclick = neueBox;
  reiterEinrichten();
  $("sp-auto").checked = ansichtEinstellungen().autoBox !== false;
  $("sp-auto").onchange = () => {
    ansichtEinstellungen({ autoBox: $("sp-auto").checked });
    if (!$("sp-auto").checked && app.auswahlBox) { app.viewer.schnittboxAus(); app.auswahlBox = false; }
    else if ($("sp-auto").checked && app.auswahl) auswahlBox(app.auswahl);
  };
  $("wk-messen").onclick = messenUmschalten;
  $("wk-roentgen").onclick = () => roentgen(!ansichtEinstellungen().roentgen);
  $("wk-roentgen").classList.toggle("an", !!ansichtEinstellungen().roentgen);
  $("schnitt-wahl").onchange = () => schnittAktivieren($("schnitt-wahl").value || null);
  schnitteZeichnen();
  { const s = schnittAktiv(); if (s) schnittAktivieren(s.id); }
  $("viewer").addEventListener("pointerup", () => setTimeout(hinweisModus, 50));
  for (const id of ["suche", "filter-status", "filter-ich"]) $(id).addEventListener("input", allesZeichnen);
  $("benutzer").onclick = async () => { app.absender = await startDialog(); zeigeBenutzer(); allesZeichnen(); };
  ladenFeld();
  $("einstellungen").onclick = panelUmschalten;
  $("projekt-einstellungen").onclick = projektEinstellungen;
  $("ausgabe").onclick = ausgabeDialog;
  $("alles").onclick = () => app.viewer.allesZeigen();
  hinweisModus();
}

function hinweisModus() {
  if (app.viewer._werkzeug) return;
  const g = app.viewer.geschoss;
  const nav = NAVIGATION[app.viewer.nav.art] || NAVIGATION.standard;
  zeigeHinweis(app.viewer.modus === "plan"
    ? `Grundriss ${g || ""} · Schnitt 1,00 m über OKFF · ziehen = verschieben, Rad = zoomen`
    : `3D${g ? " bis " + g : ""} · ${nav.hilfe}`);
}

start().catch((e) => {
  console.error(e);
  zeigeHinweis("Start fehlgeschlagen: " + e.message);
});
