// Durchbrüche als IFC4 ausgeben: je Durchbruch ein IfcBuildingElementProxy „PROVISIONFORVOID“
// mit Extrusionskörper, Pset_ProvisionForVoid und dem Prüfstand als Eigenschaftssatz „DBK_Pruefung“.
// Für Archicad, Allplan und andere, die keine Revit-Durchbrüche lesen.
// Koordinaten in mm wie in den Objektdaten (Revit: interne Koordinaten).

const GUID_ZEICHEN = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$";

/** Feste IFC-GlobalId aus einem Text (gleiche Objekt-ID = gleiche GlobalId bei jedem Export). */
async function ifcGuid(text) {
  const h = new Uint8Array(await crypto.subtle.digest("SHA-1", new TextEncoder().encode("dbk|" + text))).slice(0, 16);
  h[6] = (h[6] & 0x0f) | 0x50; h[8] = (h[8] & 0x3f) | 0x80;   // wie UUID v5
  let n = 0n;
  for (const b of h) n = (n << 8n) | BigInt(b);
  const z = [];
  for (let i = 0; i < 22; i++) { z.unshift(GUID_ZEICHEN[Number(n & 63n)]); n >>= 6n; }
  return z.join("");
}

/** STEP-Text: ' verdoppeln, \ verdoppeln, Nicht-ASCII als \X2\…\X0\. */
function txt(s) {
  if (s === null || s === undefined || s === "") return "$";
  const t = String(s).replace(/\\/g, "\\\\").replace(/'/g, "''")
    .replace(/[^\x20-\x7e]+/g, (m) => "\\X2\\" + [...m].map((c) => {
      const cp = c.codePointAt(0);
      return cp > 0xffff ? "003F" : cp.toString(16).toUpperCase().padStart(4, "0");
    }).join("") + "\\X0\\");
  return `'${t}'`;
}
const zahl = (x) => { const s = String(Math.round(Number(x) * 1000) / 1000); return s.includes(".") || s.includes("e") ? s : s + "."; };
const punkt = (p) => `(${p.map(zahl).join(",")})`;

class Schreiber {
  constructor() { this.zeilen = []; this.n = 0; }
  neu(text) { this.zeilen.push(`#${++this.n}=${text};`); return `#${this.n}`; }
}

/** Gedrehte Box: Achsen, Größe, Mitte – aus „ausrichtung“ oder der achsparallelen Box. */
function koerper(d) {
  const a = d.ausrichtung;
  if (a?.achsen?.length === 3 && a.groesse_mm?.length === 3 && a.mitte_mm?.length === 3) {
    return { achsen: a.achsen, groesse: a.groesse_mm, mitte: a.mitte_mm };
  }
  const g = d.geometrie;
  const groesse = [0, 1, 2].map((i) => g.max[i] - g.min[i]);
  return { achsen: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], groesse, mitte: [0, 1, 2].map((i) => (g.max[i] + g.min[i]) / 2) };
}

/** Dicke Richtung = Extrusionsrichtung: Decke senkrecht, sonst die kleinste Ausdehnung. */
function extrusion(d, k) {
  if (d.lage === "decke") {
    const i = [0, 1, 2].reduce((b, i) => (Math.abs(k.achsen[i][2]) > Math.abs(k.achsen[b][2]) ? i : b), 0);
    return i;
  }
  return k.groesse.indexOf(Math.min(...k.groesse));
}

/**
 * @param {Array<{id, o, werte}>} eintraege  o = ObjektZustand, werte = Prüfstand (Status, Kommentar …)
 * @param {{projekt: string, firma: string, geschosse: Array<{name, hoehe_mm}>}} info
 * @returns {Promise<string>} IFC-Datei als Text
 */
export async function durchbruecheAlsIfc(eintraege, info) {
  const w = new Schreiber();
  const jetzt = new Date().toISOString().slice(0, 19);
  const ursprung = w.neu("IFCCARTESIANPOINT((0.,0.,0.))");
  const z = w.neu("IFCDIRECTION((0.,0.,1.))");
  const x = w.neu("IFCDIRECTION((1.,0.,0.))");
  const welt = w.neu(`IFCAXIS2PLACEMENT3D(${ursprung},${z},${x})`);
  const kontext = w.neu(`IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,${welt},$)`);
  const body = w.neu(`IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,${kontext},$,.MODEL_VIEW.,$)`);
  const einheiten = w.neu(`IFCUNITASSIGNMENT((${[
    w.neu("IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)"),
    w.neu("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)"),
    w.neu("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)"),
    w.neu("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)"),
  ].join(",")}))`);
  const projekt = w.neu(`IFCPROJECT('${await ifcGuid("projekt|" + info.projekt)}',$,${txt(info.projekt)},${txt("Durchbrüche aus der Durchbruchskoordinierung")},$,$,$,(${kontext}),${einheiten})`);
  const sitePl = w.neu(`IFCLOCALPLACEMENT($,${welt})`);
  const site = w.neu(`IFCSITE('${await ifcGuid("site|" + info.projekt)}',$,'Gelände',$,$,${sitePl},$,$,.ELEMENT.,$,$,$,$,$)`);
  const bauPl = w.neu(`IFCLOCALPLACEMENT(${sitePl},${welt})`);
  const bau = w.neu(`IFCBUILDING('${await ifcGuid("bau|" + info.projekt)}',$,'Gebäude',$,$,${bauPl},$,$,.ELEMENT.,$,$,$)`);
  w.neu(`IFCRELAGGREGATES('${await ifcGuid("agg1|" + info.projekt)}',$,$,$,${projekt},(${site}))`);
  w.neu(`IFCRELAGGREGATES('${await ifcGuid("agg2|" + info.projekt)}',$,$,$,${site},(${bau}))`);

  // Geschosse: aus den Objektdaten bzw. den Geschossen des Projekts
  const geschosse = new Map();
  for (const g of info.geschosse || []) geschosse.set(g.name, g.hoehe_mm);
  const geschossVon = (d) => {
    if (d.ebene && geschosse.has(d.ebene)) return d.ebene;
    if (d.ebene && d.uk_mm !== undefined) { geschosse.set(d.ebene, Math.round(d.geometrie.min[2] - d.uk_mm)); return d.ebene; }
    if (d.ebene) { geschosse.set(d.ebene, 0); return d.ebene; }
    return null;
  };
  for (const e of eintraege) geschossVon(e.o.daten);
  if (!geschosse.size) geschosse.set("Ohne Geschoss", 0);
  const stockwerke = new Map();
  for (const [name, hoehe] of [...geschosse].sort((a, b) => a[1] - b[1])) {
    const pl = w.neu(`IFCLOCALPLACEMENT(${bauPl},${w.neu(`IFCAXIS2PLACEMENT3D(${w.neu(`IFCCARTESIANPOINT((0.,0.,${zahl(hoehe)}))`)},$,$)`)})`);
    stockwerke.set(name, { id: w.neu(`IFCBUILDINGSTOREY('${await ifcGuid("geschoss|" + name)}',$,${txt(name)},$,$,${pl},$,$,.ELEMENT.,${zahl(hoehe)})`), elemente: [] });
  }
  w.neu(`IFCRELAGGREGATES('${await ifcGuid("agg3|" + info.projekt)}',$,$,$,${bau},(${[...stockwerke.values()].map((s) => s.id).join(",")}))`);

  const unten = new Map([...stockwerke].map(([n, s]) => [n, s]));
  const erstes = [...stockwerke.values()][0];
  for (const { id, o, werte } of eintraege) {
    const d = o.daten;
    if (!d?.geometrie) continue;
    const k = koerper(d);
    const ex = extrusion(d, k);
    const [q0, q1] = [0, 1, 2].filter((i) => i !== ex);
    const achseZ = k.achsen[ex], achseX = k.achsen[q0];
    const tiefe = k.groesse[ex];
    const basis = [0, 1, 2].map((i) => k.mitte[i] - achseZ[i] * tiefe / 2);
    const lage = w.neu(`IFCAXIS2PLACEMENT3D(${w.neu(`IFCCARTESIANPOINT(${punkt(basis)})`)},${w.neu(`IFCDIRECTION(${punkt(achseZ.map((v) => Math.round(v * 1e6) / 1e6))})`)},${w.neu(`IFCDIRECTION(${punkt(achseX.map((v) => Math.round(v * 1e6) / 1e6))})`)})`);
    const platzierung = w.neu(`IFCLOCALPLACEMENT($,${lage})`);
    const profilLage = w.neu(`IFCAXIS2PLACEMENT2D(${w.neu("IFCCARTESIANPOINT((0.,0.))")},$)`);
    const rund = d.geometrie.form === "rund";
    const profil = rund
      ? w.neu(`IFCCIRCLEPROFILEDEF(.AREA.,$,${profilLage},${zahl((d.geometrie.masse?.durchmesser || Math.max(k.groesse[q0], k.groesse[q1])) / 2)})`)
      : w.neu(`IFCRECTANGLEPROFILEDEF(.AREA.,$,${profilLage},${zahl(k.groesse[q0])},${zahl(k.groesse[q1])})`);
    const koerperLage = w.neu(`IFCAXIS2PLACEMENT3D(${ursprung},$,$)`);
    const solid = w.neu(`IFCEXTRUDEDAREASOLID(${profil},${koerperLage},${z},${zahl(Math.max(tiefe, 1))})`);
    const form = w.neu(`IFCPRODUCTDEFINITIONSHAPE($,$,(${w.neu(`IFCSHAPEREPRESENTATION(${body},'Body','SweptSolid',(${solid}))`)}))`);
    const nummer = d.nummer ?? id;
    const el = w.neu(`IFCBUILDINGELEMENTPROXY('${await ifcGuid(id)}',$,${txt(nummer)},${txt(werte.Status)},${txt(d.familie || "Durchbruch")},${platzierung},${form},${txt(id)},.PROVISIONFORVOID.)`);
    (unten.get(geschossVon(d)) || erstes).elemente.push(el);

    const m = d.geometrie.masse || {};
    const laenge = (n, v) => (v ? w.neu(`IFCPROPERTYSINGLEVALUE('${n}',$,IFCPOSITIVELENGTHMEASURE(${zahl(v)}),$)`) : null);
    const label = (n, v) => w.neu(`IFCPROPERTYSINGLEVALUE(${txt(n)},$,IFCLABEL(${txt(v ?? "") === "$" ? "''" : txt(v)}),$)`);
    const pfv = [label("Shape", rund ? "Round" : "Rectangle"),
      laenge("Width", rund ? null : m.breite), laenge("Height", rund ? null : (m.hoehe || m.laenge)),
      laenge("Diameter", rund ? m.durchmesser : null), laenge("Depth", m.tiefe || tiefe)].filter(Boolean);
    const ps1 = w.neu(`IFCPROPERTYSET('${await ifcGuid("pfv|" + id)}',$,'Pset_ProvisionForVoid',$,(${pfv.join(",")}))`);
    const dbk = Object.entries({ ID: id, Nummer: nummer, ...werte }).map(([n, v]) => label(n, v));
    const ps2 = w.neu(`IFCPROPERTYSET('${await ifcGuid("dbk|" + id)}',$,'DBK_Pruefung',$,(${dbk.join(",")}))`);
    w.neu(`IFCRELDEFINESBYPROPERTIES('${await ifcGuid("r1|" + id)}',$,$,$,(${el}),${ps1})`);
    w.neu(`IFCRELDEFINESBYPROPERTIES('${await ifcGuid("r2|" + id)}',$,$,$,(${el}),${ps2})`);
  }
  for (const [name, s] of stockwerke) {
    if (s.elemente.length) w.neu(`IFCRELCONTAINEDINSPATIALSTRUCTURE('${await ifcGuid("in|" + name)}',$,$,$,(${s.elemente.join(",")}),${s.id})`);
  }
  return ["ISO-10303-21;", "HEADER;",
    "FILE_DESCRIPTION(('ViewDefinition [ReferenceView_V1.2]'),'2;1');",
    `FILE_NAME(${txt("Durchbrueche.ifc")},'${jetzt}',(${txt(info.firma || "")}),(${txt(info.firma || "")}),'Durchbruchskoordinierung','Durchbruchskoordinierung','');`,
    "FILE_SCHEMA(('IFC4'));", "ENDSEC;", "DATA;", ...w.zeilen, "ENDSEC;", "END-ISO-10303-21;", ""].join("\n");
}
