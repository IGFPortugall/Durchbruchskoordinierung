// Durchbrüche aus einer IFC-Datei lesen (für alle, die nicht mit Revit und dem DBK-Werkzeug arbeiten).
//
// Gesucht werden
//   - IfcOpeningElement / IfcOpeningStandardCase, die nicht von Tür oder Fenster gefüllt sind,
//   - IfcBuildingElementProxy / IfcVirtualElement mit „Provision for Void“ oder passendem Namen.
// Ergebnis: Objektdaten wie aus Revit (DATENFORMAT.md, „Objektdaten“), Koordinaten in mm (Z oben).
// web-ifc liefert Meter mit Y oben: Revit/IFC (x, y, z) = web-ifc (x, -z, y).

import * as WEBIFC from "web-ifc";
import { WEB_IFC_WASM } from "./bibliotheken.js";
import { geometrieHash } from "./kern.js";

const T = WEBIFC;
const KLASSEN = {
  [T.IFCOPENINGELEMENT]: "Öffnung (IfcOpeningElement)",
  ...(T.IFCOPENINGSTANDARDCASE ? { [T.IFCOPENINGSTANDARDCASE]: "Öffnung (IfcOpeningStandardCase)" } : {}),
  [T.IFCBUILDINGELEMENTPROXY]: "Platzhalter (IfcBuildingElementProxy)",
  [T.IFCVIRTUALELEMENT]: "Virtuelles Element (IfcVirtualElement)",
};
const DECKEN = new Set([T.IFCSLAB, T.IFCROOF, T.IFCCOVERING, ...(T.IFCSLABSTANDARDCASE ? [T.IFCSLABSTANDARDCASE] : [])]);
const WAENDE = new Set([T.IFCWALL, T.IFCWALLSTANDARDCASE, T.IFCCURTAINWALL, T.IFCBEAM, T.IFCCOLUMN,
  ...(T.IFCWALLELEMENTEDCASE ? [T.IFCWALLELEMENTEDCASE] : [])]);
/** Name oder Typ, der auf einen Durchbruch hinweist – diese Gruppen sind vorausgewählt. */
export const DURCHBRUCH_NAME = /provision|void|durchbruch|aussparung|schlitz|öffnung|oeffnung|opening|kernbohrung|dbk/i;

let api = null;
async function webIfc() {
  if (api) return api;
  const a = new WEBIFC.IfcAPI();
  a.SetWasmPath(WEB_IFC_WASM, true);
  await a.Init();
  api = a;
  return a;
}

const wert = (x) => (x && typeof x === "object" && "value" in x ? x.value : x);
const ids = (vec) => { const r = []; for (let i = 0; i < vec.size(); i++) r.push(vec.get(i)); return r; };
const refs = (x) => (Array.isArray(x) ? x : x ? [x] : []).map(wert).filter((v) => typeof v === "number");

/** Länge der IFC-Einheit in mm (für Höhen der Geschosse und Maße aus Eigenschaftssätzen). */
function einheitMm(a, m) {
  try {
    for (const id of ids(a.GetLineIDsWithType(m, T.IFCUNITASSIGNMENT))) {
      for (const u of refs(a.GetLine(m, id).Units)) {
        const e = a.GetLine(m, u);
        if (wert(e.UnitType) !== "LENGTHUNIT") continue;
        if (e.type === T.IFCSIUNIT) return { MILLI: 1, CENTI: 10, DECI: 100 }[wert(e.Prefix)] ?? 1000;
        const n = String(wert(e.Name) || "").toUpperCase();
        if (n.includes("FOOT")) return 304.8;
        if (n.includes("INCH")) return 25.4;
      }
    }
  } catch { /* Standard */ }
  return 1000;
}

/**
 * Liest die Datei und liefert die Kandidaten, gruppiert nach Klasse und Typname.
 * @returns {Promise<{gruppen: Array<{schluessel, klasse, typ, anzahl, vorgewaehlt}>, kandidaten: Array, geschosse: Array}>}
 */
export async function durchbruecheLesen(bytes, fortschritt = () => {}) {
  const a = await webIfc();
  fortschritt("IFC wird geöffnet …");
  const m = a.OpenModel(new Uint8Array(bytes), { COORDINATE_TO_ORIGIN: false });
  try {
    const mm = einheitMm(a, m);
    // Geschosse
    const geschosse = ids(a.GetLineIDsWithType(m, T.IFCBUILDINGSTOREY)).map((id) => {
      const s = a.GetLine(m, id);
      return { id, name: wert(s.Name) || wert(s.LongName) || `Geschoss ${id}`, hoehe_mm: Math.round((Number(wert(s.Elevation)) || 0) * mm) };
    }).sort((x, y) => x.hoehe_mm - y.hoehe_mm);
    const geschossVon = new Map();
    for (const id of ids(a.GetLineIDsWithType(m, T.IFCRELCONTAINEDINSPATIALSTRUCTURE))) {
      const r = a.GetLine(m, id);
      const st = geschosse.find((g) => g.id === wert(r.RelatingStructure));
      if (st) for (const e of refs(r.RelatedElements)) geschossVon.set(e, st);
    }
    // Öffnungen: gefüllt (Tür/Fenster) überspringen, Wirt merken
    const gefuellt = new Set();
    for (const id of ids(a.GetLineIDsWithType(m, T.IFCRELFILLSELEMENT))) gefuellt.add(wert(a.GetLine(m, id).RelatingOpeningElement));
    const wirtVon = new Map();
    for (const id of ids(a.GetLineIDsWithType(m, T.IFCRELVOIDSELEMENT))) {
      const r = a.GetLine(m, id);
      wirtVon.set(wert(r.RelatedOpeningElement), wert(r.RelatingBuildingElement));
    }
    // Typnamen
    const typVon = new Map();
    for (const id of ids(a.GetLineIDsWithType(m, T.IFCRELDEFINESBYTYPE))) {
      const r = a.GetLine(m, id);
      let name = "";
      try { name = wert(a.GetLine(m, wert(r.RelatingType)).Name) || ""; } catch { /* ohne Typ */ }
      for (const e of refs(r.RelatedObjects)) typVon.set(e, name);
    }

    const kandidaten = [];
    for (const [code, klasse] of Object.entries(KLASSEN)) {
      const c = Number(code);
      for (const id of ids(a.GetLineIDsWithType(m, c))) {
        if (gefuellt.has(id)) continue;
        const e = a.GetLine(m, id);
        const vordefiniert = String(wert(e.PredefinedType) || "");
        const typ = typVon.get(id) || wert(e.ObjectType) || "";
        const name = wert(e.Name) || "";
        const istOeffnung = c === T.IFCOPENINGELEMENT || c === T.IFCOPENINGSTANDARDCASE;
        const passend = istOeffnung || /PROVISIONFORVOID/i.test(vordefiniert) || DURCHBRUCH_NAME.test(`${typ} ${name}`);
        const wirt = wirtVon.get(id);
        let wirtKlasse = null;
        try { if (wirt) wirtKlasse = a.GetLineType(m, wirt); } catch { /* ohne Wirt */ }
        kandidaten.push({
          id, code: c, klasse, guid: wert(e.GlobalId), name, typ, tag: wert(e.Tag) || "",
          vordefiniert, passend, wirtKlasse,
          geschoss: geschossVon.get(id) || (wirt && geschossVon.get(wirt)) || null,
          schluessel: `${klasse} · ${typ || (vordefiniert && vordefiniert !== "NOTDEFINED" ? vordefiniert : "ohne Typ")}`,
        });
      }
    }
    // Geometrie nur für Kandidaten
    const psets = eigenschaften(a, m, new Set(kandidaten.map((k) => k.id)), mm);
    let n = 0;
    for (const k of kandidaten) {
      if (++n % 50 === 0) fortschritt(`Geometrie ${n} / ${kandidaten.length} …`);
      k.box = boxAusGeometrie(a, m, k.id);
      k.pset = psets.get(k.id) || {};
    }
    const mitBox = kandidaten.filter((k) => k.box);
    const gruppen = new Map();
    for (const k of mitBox) {
      const g = gruppen.get(k.schluessel) || { schluessel: k.schluessel, klasse: k.klasse, typ: k.typ, anzahl: 0, vorgewaehlt: false, ohnePassend: 0 };
      g.anzahl++;
      if (k.passend) g.vorgewaehlt = true;
      gruppen.set(k.schluessel, g);
    }
    return { gruppen: [...gruppen.values()].sort((x, y) => (y.vorgewaehlt - x.vorgewaehlt) || x.schluessel.localeCompare(y.schluessel)),
      kandidaten: mitBox, ohneGeometrie: kandidaten.length - mitBox.length, geschosse: geschosse.map(({ name, hoehe_mm }) => ({ name, hoehe_mm })) };
  } finally {
    a.CloseModel(m);
  }
}

/** Gedrehte Box (Achsen aus der Platzierung) und achsparallele Box in mm, Z oben. */
function boxAusGeometrie(a, m, id) {
  let flat;
  try { flat = a.GetFlatMesh(m, id); } catch { return null; }
  const punkte = [];
  let achsen = null;
  for (let i = 0; i < flat.geometries.size(); i++) {
    const pg = flat.geometries.get(i);
    const t = pg.flatTransformation;
    const geo = a.GetGeometry(m, pg.geometryExpressID);
    const v = a.GetVertexArray(geo.GetVertexData(), geo.GetVertexDataSize());
    for (let j = 0; j < v.length; j += 6) {
      const x = v[j], y = v[j + 1], z = v[j + 2];
      const wx = t[0] * x + t[4] * y + t[8] * z + t[12];
      const wy = t[1] * x + t[5] * y + t[9] * z + t[13];
      const wz = t[2] * x + t[6] * y + t[10] * z + t[14];
      punkte.push([wx * 1000, -wz * 1000, wy * 1000]);
    }
    if (!achsen) {
      achsen = [0, 1, 2].map((c) => {
        const ax = t[c * 4], ay = t[c * 4 + 1], az = t[c * 4 + 2];
        const l = Math.hypot(ax, ay, az) || 1;
        return [ax / l, -az / l, ay / l];
      });
    }
    geo.delete?.();
  }
  if (!punkte.length) return null;
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (const p of punkte) for (let i = 0; i < 3; i++) { if (p[i] < min[i]) min[i] = p[i]; if (p[i] > max[i]) max[i] = p[i]; }
  // Ausdehnung je lokaler Achse
  const proj = achsen.map((ach) => {
    let lo = Infinity, hi = -Infinity;
    for (const p of punkte) { const s = p[0] * ach[0] + p[1] * ach[1] + p[2] * ach[2]; if (s < lo) lo = s; if (s > hi) hi = s; }
    return [lo, hi];
  });
  const groesse = proj.map(([lo, hi]) => hi - lo);
  const mitte = [0, 1, 2].map((k) => achsen.reduce((s, ach, i) => s + ach[k] * (proj[i][0] + proj[i][1]) / 2, 0));
  // Rund? Querschnitt quadratisch und keine Punkte in den Ecken
  const dick = groesse.indexOf(Math.min(...groesse));
  const quer = [0, 1, 2].filter((i) => i !== dick);
  let rund = false;
  if (Math.abs(groesse[quer[0]] - groesse[quer[1]]) < 0.02 * Math.max(...groesse) && punkte.length >= 24) {
    const r0 = groesse[quer[0]] / 2;
    const mq = quer.map((i) => (proj[i][0] + proj[i][1]) / 2);
    let weit = 0;
    for (const p of punkte) {
      const d = Math.hypot(...quer.map((i, n) => p[0] * achsen[i][0] + p[1] * achsen[i][1] + p[2] * achsen[i][2] - mq[n]));
      if (d > weit) weit = d;
    }
    rund = weit < r0 * 1.15;   // Rechteck: Ecken bei r0 · √2
  }
  return { min, max, achsen, groesse, mitte, dick, rund };
}

/** Maße aus Pset_ProvisionForVoid (falls vorhanden), in mm – je Kandidat ein dict. */
function eigenschaften(a, m, gesucht, mm) {
  const ergebnis = new Map();
  try {
    for (const rid of ids(a.GetLineIDsWithType(m, T.IFCRELDEFINESBYPROPERTIES))) {
      const rel = a.GetLine(m, rid);
      const betroffen = refs(rel.RelatedObjects).filter((o) => gesucht.has(o));
      if (!betroffen.length) continue;
      const ps = a.GetLine(m, wert(rel.RelatingPropertyDefinition));
      if (!/ProvisionForVoid/i.test(String(wert(ps.Name) || ""))) continue;
      const r = {};
      for (const pid of refs(ps.HasProperties)) {
        const p = a.GetLine(m, pid);
        const n = String(wert(p.Name) || "").toLowerCase(), w = wert(p.NominalValue);
        if (n === "shape") r.form = String(w || "");
        else if (["width", "height", "depth", "diameter"].includes(n) && typeof w === "number") r[n] = Math.round(w * mm);
      }
      for (const o of betroffen) ergebnis.set(o, { ...(ergebnis.get(o) || {}), ...r });
    }
  } catch (e) { console.warn("Eigenschaftssätze nicht lesbar", e); }
  return ergebnis;
}

/** Objektdaten für einen Kandidaten, wie sammeln.objektdaten in Revit. */
export async function objektdaten(k, modell, dateiname) {
  const b = k.box, ps = k.pset || {};
  const senkrecht = (i) => Math.abs(b.achsen[i][2]);
  let lage;
  if (k.wirtKlasse != null && DECKEN.has(k.wirtKlasse)) lage = "decke";
  else if (k.wirtKlasse != null && WAENDE.has(k.wirtKlasse)) lage = "wand";
  else lage = senkrecht(b.dick) > 0.7 ? "decke" : "wand";
  const quer = [0, 1, 2].filter((i) => i !== b.dick);
  const rund = b.rund || /round|rund|circ/i.test(ps.form || "") || ps.diameter > 0;
  const g = (x) => Math.round(x);
  const tiefe = g(ps.depth || b.groesse[b.dick]);
  let masse;
  if (rund) masse = { durchmesser: g(ps.diameter || Math.max(...quer.map((i) => b.groesse[i]))), tiefe };
  else if (lage === "wand") {
    const hoch = senkrecht(quer[0]) >= senkrecht(quer[1]) ? quer[0] : quer[1];
    const breit = quer.find((i) => i !== hoch);
    masse = { breite: g(ps.width || b.groesse[breit]), hoehe: g(ps.height || b.groesse[hoch]), tiefe };
  } else {
    const [k1, k2] = quer.map((i) => b.groesse[i]).sort((x, y) => x - y);
    masse = { breite: g(ps.width || k1), laenge: g(ps.height || k2), tiefe };
  }
  const geometrie = { min: b.min.map(g), max: b.max.map(g), form: rund ? "rund" : "rechteck", masse };
  const ebene = k.geschoss || null;
  const d = {
    nummer: k.name || k.tag || k.guid,
    kategorie: k.klasse, familie: k.typ || k.name || "", typ: k.vordefiniert && k.vordefiniert !== "NOTDEFINED" ? k.vordefiniert : "",
    ebene: ebene ? ebene.name : "",
    ifc_guid: k.guid, modell, quelle: dateiname,
    geometrie, geometrie_hash: await geometrieHash(geometrie),
    lage,
    masse_quelle: Object.fromEntries(Object.keys(masse).map((x) => [x, ps[{ breite: "width", hoehe: "height", laenge: "height", tiefe: "depth", durchmesser: "diameter" }[x]] ? "Pset_ProvisionForVoid" : "IFC-Geometrie"])),
    ausrichtung: { mitte_mm: b.mitte.map(g), achsen: b.achsen.map((x) => x.map((v) => Math.round(v * 1e6) / 1e6)), groesse_mm: b.groesse.map(g) },
    flaeche_m2: Math.round((rund ? Math.PI * (masse.durchmesser / 2000) ** 2 : (masse.breite * (masse.hoehe || masse.laenge)) / 1e6) * 1000) / 1000,
  };
  if (ebene) { d.uk_mm = g(b.min[2] - ebene.hoehe_mm); d.ok_mm = g(b.max[2] - ebene.hoehe_mm); }
  if (k.wirtKlasse != null) d.wirt = { kategorie: DECKEN.has(k.wirtKlasse) ? "Geschossdecken" : WAENDE.has(k.wirtKlasse) ? "Wände" : "Sonstiges" };
  return d;
}
