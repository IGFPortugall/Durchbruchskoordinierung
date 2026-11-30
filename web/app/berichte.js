// Ausgaben: Excel-Liste, PDF-Prüfbericht, BCF 2.1 (Export und Import).
// Alles im Browser; Eingabe sind aufbereitete Einträge aus main.js (berichtEintrag):
//   { id, nummer, modell, stand, ebene, lage, masseText, masse: {breite, hoehe, laenge, tiefe, durchmesser},
//     uk, ok, wirt, status, wirkung, pflicht, wartetAuf, einreichung, runde, frist, ueberfaellig,
//     entschieden: {rolle, person, datum}, kommentar, rollen: {Rollenname: Status}, mitte: [x, y, z] mm,
//     ifcGuid, verlauf: [{zeit, wer, art, text, id}] }

import { zipSync, unzipSync, strToU8, strFromU8 } from "fflate";

const xml = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]))
  .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "");
const WIRKUNG_FARBE = { freigabe: "639922", blockiert: "E24B4A", offen: "EF9F27", entfaellt: "A1A1AA" };

/** Feste UUID aus einem Text (gleiche Eingabe = gleiche UUID). */
export async function uuidAus(text) {
  const h = new Uint8Array(await crypto.subtle.digest("SHA-1", new TextEncoder().encode("dbk-bcf|" + text))).slice(0, 16);
  h[6] = (h[6] & 0x0f) | 0x50; h[8] = (h[8] & 0x3f) | 0x80;
  const x = [...h].map((b) => b.toString(16).padStart(2, "0")).join("");
  return `${x.slice(0, 8)}-${x.slice(8, 12)}-${x.slice(12, 16)}-${x.slice(16, 20)}-${x.slice(20)}`;
}

// ---------------------------------------------------------------- Excel

function spalte(i) { let s = ""; i++; while (i > 0) { const r = (i - 1) % 26; s = String.fromCharCode(65 + r) + s; i = Math.floor((i - 1) / 26); } return s; }

/** Minimales XLSX: ein Blatt, Kopfzeile fett und fixiert, Autofilter, Statusspalte farbig. */
function xlsx(blatt, kopf, zeilen, breiten) {
  const stil = { freigabe: 3, blockiert: 4, offen: 5, entfaellt: 6 };
  const zelle = (v, r, c, s = 0) => {
    const ref = `${spalte(c)}${r}`, st = s ? ` s="${s}"` : "";
    if (v === null || v === undefined || v === "") return st ? `<c r="${ref}"${st}/>` : "";
    if (typeof v === "number" && Number.isFinite(v)) return `<c r="${ref}"${st}><v>${v}</v></c>`;
    return `<c r="${ref}"${st} t="inlineStr"><is><t xml:space="preserve">${xml(v)}</t></is></c>`;
  };
  const daten = [
    `<row r="1">${kopf.map((k, c) => zelle(k, 1, c, 1)).join("")}</row>`,
    ...zeilen.map((z, i) => `<row r="${i + 2}">${z.map((v, c) => (v && typeof v === "object" && "v" in v)
      ? zelle(v.v, i + 2, c, stil[v.wirkung] || 2) : zelle(v, i + 2, c, 2)).join("")}</row>`),
  ].join("");
  const letzte = `${spalte(kopf.length - 1)}${zeilen.length + 1}`;
  const sheet = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
<cols>${breiten.map((b, i) => `<col min="${i + 1}" max="${i + 1}" width="${b}" customWidth="1"/>`).join("")}</cols>
<sheetData>${daten}</sheetData><autoFilter ref="A1:${letzte}"/></worksheet>`;
  const fuell = (rgb) => `<fill><patternFill patternType="solid"><fgColor rgb="FF${rgb}"/><bgColor indexed="64"/></patternFill></fill>`;
  const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="10"/><name val="Calibri"/></font></fonts>
<fills count="7"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${fuell("EFEEE9")}${fuell("E3EFD6")}${fuell("F8D9D9")}${fuell("FCEBD2")}${fuell("ECECEE")}</fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
${[3, 4, 5, 6].map((f) => `<xf numFmtId="0" fontId="0" fillId="${f}" borderId="0" xfId="0" applyFill="1" applyAlignment="1"><alignment vertical="top"/></xf>`).join("")}
</cellXfs></styleSheet>`;
  const dateien = {
    "[Content_Types].xml": `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`,
    "_rels/.rels": `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    "xl/workbook.xml": `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="${xml(blatt.slice(0, 31))}" sheetId="1" r:id="rId1"/></sheets>
<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'${xml(blatt.slice(0, 31))}'!$A$1:$${spalte(kopf.length - 1)}$${zeilen.length + 1}</definedName></definedNames></workbook>`,
    "xl/_rels/workbook.xml.rels": `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`,
    "xl/worksheets/sheet1.xml": sheet,
    "xl/styles.xml": styles,
  };
  return zipSync(Object.fromEntries(Object.entries(dateien).map(([k, v]) => [k, strToU8(v)])));
}

/** Beliebige Tabelle als XLSX; Zellen als Wert oder {v, wirkung} (farbig: freigabe/blockiert/offen/entfaellt). */
export function tabelleExcel(blatt, kopf, zeilen, breiten) { return xlsx(blatt, kopf, zeilen, breiten); }

/** Excel-Liste: eine Zeile je Durchbruch, je Rolle eine Statusspalte. */
export function excelListe(eintraege, rollenNamen) {
  const kopf = ["Nummer", "Modell", "Stand", "Ebene", "Lage", "Form", "Breite / Ø [mm]", "Höhe / Länge [mm]", "Tiefe [mm]",
    "UK [m]", "OK [m]", "Wirt", "Status", "Pflicht frei", "Wartet auf", "Einreichung", "Runde", "Frist", "Überfällig",
    "Entschieden (Rolle)", "Entschieden (Person)", "Datum", "Letzter Kommentar", ...rollenNamen, "X [mm]", "Y [mm]", "Z [mm]", "ID"];
  const m = (v) => (v == null ? null : Math.round(v));
  const zeilen = eintraege.map((e) => [
    e.nummer, e.modell, e.stand, e.ebene, e.lage === "decke" ? "Decke" : e.lage === "wand" ? "Wand" : "",
    e.masse.durchmesser ? "rund" : "eckig", m(e.masse.durchmesser || e.masse.breite), m(e.masse.hoehe || e.masse.laenge), m(e.masse.tiefe),
    e.uk == null ? null : Math.round(e.uk) / 1000, e.ok == null ? null : Math.round(e.ok) / 1000, e.wirt,
    { v: e.status, wirkung: e.wirkung }, e.pflicht, e.wartetAuf, e.einreichung, e.runde, e.frist, e.ueberfaellig ? "ja" : "",
    e.entschieden.rolle, e.entschieden.person, e.entschieden.datum, e.kommentar,
    ...rollenNamen.map((r) => e.rollen[r] || ""), ...e.mitte.map(m), e.id,
  ]);
  const breiten = [14, 8, 16, 14, 7, 7, 10, 10, 8, 7, 7, 14, 16, 8, 14, 11, 14, 11, 8, 14, 20, 15, 40, ...rollenNamen.map(() => 13), 9, 9, 9, 30];
  return xlsx("Durchbrüche", kopf, zeilen, breiten);
}

// ---------------------------------------------------------------- PDF

// Standardschrift von jsPDF kann nur WinAnsi (Latin-1 plus einige Zeichen) – alles andere ersetzen.
const WINANSI_EXTRA = "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ";
function pdfText(s) {
  return String(s ?? "").replace(/[×]/g, "x").replace(/[−]/g, "-").replace(/[→]/g, "->").replace(/[≥]/g, ">=").replace(/[≤]/g, "<=")
    .replace(/[^ -~ -ÿ\n]/g, (c) => (WINANSI_EXTRA.includes(c) ? c : "?"));
}

const RGB = { freigabe: [99, 153, 34], blockiert: [226, 75, 74], offen: [239, 159, 39], entfaellt: [161, 161, 170] };

/**
 * PDF-Prüfbericht: Deckblatt mit Zusammenfassung, dann je Durchbruch eine halbe Seite.
 * bilder: Map id -> {d3: {bild, breite, hoehe}, plan: {…}} (optional)
 */
export async function pdfBericht(eintraege, info, bilder = new Map(), fortschritt = () => {}) {
  const { jsPDF } = await import("jspdf");
  const pdf = new jsPDF({ unit: "mm", format: "a4", compress: true });
  const B = 210, H = 297, R = 15;
  const t = (s, x, y, o) => pdf.text(pdfText(s), x, y, o);
  const fusszeile = () => {
    pdf.setFontSize(7.5); pdf.setTextColor(140);
    t(`${info.projekt} · Prüfbericht Durchbrüche · ${info.datum}`, R, H - 8);
    t(`Seite ${pdf.getNumberOfPages()}`, B - R, H - 8, { align: "right" });
    pdf.setTextColor(0);
  };

  // Deckblatt
  pdf.setFont("helvetica", "bold"); pdf.setFontSize(20);
  t("Prüfbericht Durchbrüche", R, 32);
  pdf.setFont("helvetica", "normal"); pdf.setFontSize(11);
  t(info.projekt, R, 41);
  pdf.setFontSize(9); pdf.setTextColor(90);
  t(`Stand ${info.datum} · erstellt von ${info.autor}`, R, 48);
  t(`Auswahl: ${info.auswahl}`, R, 53);
  pdf.setTextColor(0);
  const zahl = (f) => eintraege.filter(f).length;
  const kacheln = [
    ["Durchbrüche", eintraege.length, [60, 60, 60]],
    ["In Prüfung", zahl((e) => e.wirkung === "offen"), RGB.offen],
    ["Abgelehnt", zahl((e) => e.wirkung === "blockiert"), RGB.blockiert],
    ["Freigegeben", zahl((e) => e.wirkung === "freigabe"), RGB.freigabe],
    ["Entfällt", zahl((e) => e.wirkung === "entfaellt"), RGB.entfaellt],
    ["Überfällig", zahl((e) => e.ueberfaellig), RGB.blockiert],
  ];
  const kb = (B - 2 * R - 5 * 4) / 6;
  kacheln.forEach(([name, n, farbe], i) => {
    const x = R + i * (kb + 4);
    pdf.setDrawColor(...farbe); pdf.setLineWidth(0.6); pdf.roundedRect(x, 62, kb, 22, 2, 2);
    pdf.setFontSize(18); pdf.setFont("helvetica", "bold"); pdf.setTextColor(...farbe); t(String(n), x + 3, 74);
    pdf.setFontSize(8); pdf.setFont("helvetica", "normal"); pdf.setTextColor(80); t(name, x + 3, 80);
  });
  pdf.setTextColor(0);
  // Je Rolle: offene Pflichtprüfungen
  let y = 98;
  pdf.setFont("helvetica", "bold"); pdf.setFontSize(11); t("Je Rolle", R, y); y += 6;
  pdf.setFontSize(8.5);
  const spalten = [R, R + 55, R + 85, R + 115, R + 145];
  ["Rolle", "freigegeben", "abgelehnt", "offen (Pflicht)", "andere"].forEach((k, i) => t(k, spalten[i], y));
  pdf.setFont("helvetica", "normal"); y += 2; pdf.setDrawColor(200); pdf.setLineWidth(0.2); pdf.line(R, y, B - R, y); y += 4.5;
  for (const r of info.rollenUebersicht) {
    [r.name, r.frei, r.abgelehnt, r.offen, r.andere].forEach((v, i) => t(String(v), spalten[i], y));
    y += 5;
  }
  // Je Stand
  y += 6;
  pdf.setFont("helvetica", "bold"); pdf.setFontSize(11); t("Je Stand", R, y); y += 6;
  pdf.setFontSize(8.5);
  ["Stand", "Durchbrüche", "in Prüfung", "abgelehnt", "frei"].forEach((k, i) => t(k, spalten[i], y));
  pdf.setFont("helvetica", "normal"); y += 2; pdf.line(R, y, B - R, y); y += 4.5;
  const staende = new Map();
  for (const e of eintraege) {
    const s = staende.get(e.stand || "ohne Stand") || { n: 0, offen: 0, blockiert: 0, freigabe: 0 };
    s.n++; if (s[e.wirkung] !== undefined) s[e.wirkung]++;
    staende.set(e.stand || "ohne Stand", s);
  }
  for (const [name, s] of staende) {
    if (y > H - 25) break;
    [name, s.n, s.offen, s.blockiert, s.freigabe].forEach((v, i) => t(String(v), spalten[i], y));
    y += 5;
  }
  // Überfällige
  const ueber = eintraege.filter((e) => e.ueberfaellig);
  if (ueber.length && y < H - 40) {
    y += 6;
    pdf.setFont("helvetica", "bold"); pdf.setFontSize(11); pdf.setTextColor(...RGB.blockiert); t(`Überfällig (${ueber.length})`, R, y);
    pdf.setTextColor(0); pdf.setFont("helvetica", "normal"); pdf.setFontSize(8.5); y += 5.5;
    const text = pdf.splitTextToSize(pdfText(ueber.map((e) => `${e.nummer} (Frist ${e.frist})`).join(", ")), B - 2 * R);
    pdf.text(text.slice(0, Math.max(1, Math.floor((H - 22 - y) / 4))), R, y);
  }
  fusszeile();

  // Je Durchbruch eine halbe Seite
  const halbe = (H - 20) / 2;
  for (let i = 0; i < eintraege.length; i++) {
    const e = eintraege[i];
    fortschritt(i, eintraege.length);
    if (i % 2 === 0) { pdf.addPage(); fusszeile(); }
    const y0 = 10 + (i % 2) * halbe;
    if (i % 2 === 1) { pdf.setDrawColor(210); pdf.setLineWidth(0.2); pdf.line(R, y0 - 2, B - R, y0 - 2); }
    // Kopf
    pdf.setFont("helvetica", "bold"); pdf.setFontSize(13); t(e.nummer, R, y0 + 7);
    const farbe = RGB[e.wirkung] || RGB.offen;
    pdf.setFontSize(8.5);
    const sb = pdf.getTextWidth(pdfText(e.status)) + 6;
    pdf.setFillColor(...farbe); pdf.roundedRect(B - R - sb, y0 + 2.2, sb, 6, 1.5, 1.5, "F");
    pdf.setTextColor(255); t(e.status, B - R - sb / 2, y0 + 6.3, { align: "center" }); pdf.setTextColor(0);
    if (e.ueberfaellig) { pdf.setTextColor(...RGB.blockiert); t(`überfällig seit ${e.frist}`, B - R - sb - 3, y0 + 6.3, { align: "right" }); pdf.setTextColor(0); }
    pdf.setFont("helvetica", "normal"); pdf.setFontSize(9); pdf.setTextColor(80);
    t([e.masseText, e.ebene, e.modell].filter(Boolean).join(" · "), R, y0 + 12.5);
    pdf.setTextColor(0);
    // Bilder
    const bb = bilder.get(e.id) || {};
    const bw = (B - 2 * R - 4) / 2, bh = 58, by = y0 + 15;
    for (const [k, bild, titel] of [[0, bb.d3, "3D"], [1, bb.plan, "Grundriss"]]) {
      const bx = R + k * (bw + 4);
      pdf.setDrawColor(220); pdf.setLineWidth(0.2); pdf.rect(bx, by, bw, bh);
      if (bild?.bild) {
        const s = Math.min(bw / bild.breite, bh / bild.hoehe);
        const w = bild.breite * s, h = bild.hoehe * s;
        pdf.addImage(bild.bild, "JPEG", bx + (bw - w) / 2, by + (bh - h) / 2, w, h);
      } else { pdf.setFontSize(8); pdf.setTextColor(150); t("kein Bild", bx + bw / 2, by + bh / 2, { align: "center" }); pdf.setTextColor(0); }
      pdf.setFontSize(7); pdf.setFillColor(255, 255, 255); pdf.rect(bx + 1, by + 1, pdf.getTextWidth(titel) + 3, 4, "F");
      t(titel, bx + 2.5, by + 4);
    }
    // Daten links, Verlauf rechts
    const ty = by + bh + 6;
    pdf.setFontSize(8);
    const daten = [
      ["Stand", e.stand], ["Runde", e.runde], ["Frist", e.frist], ["Wirt", e.wirt], ["Einreichung", e.einreichung],
      ["Pflicht frei", e.pflicht], ["Wartet auf", e.wartetAuf],
      ...Object.entries(e.rollen).map(([r, s]) => [r, s || "–"]),
    ].filter(([, v]) => v);
    let yy = ty;
    for (const [k, v] of daten) {
      if (yy > y0 + halbe - 6) break;
      pdf.setTextColor(110); t(k, R, yy); pdf.setTextColor(0);
      t(pdf.splitTextToSize(pdfText(v), bw - 28)[0], R + 26, yy);
      yy += 4;
    }
    const vx = R + bw + 4;
    pdf.setFont("helvetica", "bold"); t("Verlauf", vx, ty); pdf.setFont("helvetica", "normal");
    yy = ty + 4.5;
    for (const v of [...e.verlauf].reverse()) {
      if (yy > y0 + halbe - 6) { pdf.setTextColor(140); t("…", vx, yy); pdf.setTextColor(0); break; }
      pdf.setTextColor(110); t(`${v.zeit} · ${v.wer}`, vx, yy); pdf.setTextColor(0);
      yy += 3.6;
      const zeilen = pdf.splitTextToSize(pdfText([v.art, v.text].filter(Boolean).join(": ")), bw).slice(0, 3);
      pdf.text(zeilen, vx, yy);
      yy += zeilen.length * 3.6 + 1.2;
    }
  }
  fortschritt(eintraege.length, eintraege.length);
  return pdf.output("arraybuffer");
}

// ---------------------------------------------------------------- BCF 2.1

const BCF_STATUS_FREI = /^(closed|resolved|approved|done|freigegeben|erledigt|geschlossen)$/i;
const BCF_STATUS_ABGELEHNT = /^(rejected|abgelehnt)$/i;

/** Kamera schräg von oben auf den Durchbruch (wie das 3D-Bild im Bericht), Projektkoordinaten in m. */
function kamera(mitte) {
  const z = mitte.map((v) => v / 1000);
  const p = [z[0] + 6, z[1] - 8, z[2] + 4.5];
  const d = [z[0] - p[0], z[1] - p[1], z[2] - p[2]];
  const l = Math.hypot(...d);
  const r = d.map((v) => v / l);
  // Oben senkrecht zur Blickrichtung, möglichst Z
  const up = [-r[0] * r[2], -r[1] * r[2], 1 - r[2] * r[2]];
  const lu = Math.hypot(...up);
  return { p, r, up: up.map((v) => v / lu) };
}
const xyz = (tag, v) => `<${tag}><X>${v[0].toFixed(4)}</X><Y>${v[1].toFixed(4)}</Y><Z>${v[2].toFixed(4)}</Z></${tag}>`;

/** BCF-Zip: je Durchbruch ein Thema mit Status, Daten, Verlauf als Kommentare, Blickpunkt und Bild. */
export async function bcfExport(eintraege, info, bilder = new Map()) {
  const dateien = {
    "bcf.version": `<?xml version="1.0" encoding="UTF-8"?>
<Version VersionId="2.1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="version.xsd"><DetailedVersion>2.1</DetailedVersion></Version>`,
    "project.bcfp": `<?xml version="1.0" encoding="UTF-8"?>
<ProjectExtension xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Project ProjectId="${await uuidAus("projekt|" + info.projekt)}"><Name>${xml(info.projekt)}</Name></Project><ExtensionSchema></ExtensionSchema></ProjectExtension>`,
  };
  let index = 0;
  for (const e of eintraege) {
    const guid = await uuidAus("thema|" + e.id), vp = await uuidAus("blick|" + e.id);
    const jetzt = new Date().toISOString().replace(/\.\d+Z$/, "Z");
    const erste = e.verlauf[0];
    const beschreibung = [e.masseText, e.ebene && `Ebene ${e.ebene}`, e.wirt && `Wirt ${e.wirt}`, e.stand && `Stand ${e.stand}`,
      e.runde && `Runde ${e.runde}`, e.pflicht && `Pflicht frei ${e.pflicht}`, e.wartetAuf && `Wartet auf ${e.wartetAuf}`,
      ...Object.entries(e.rollen).map(([r, s]) => `${r}: ${s || "–"}`), `DBK-ID: ${e.id}`].filter(Boolean).join("\n");
    const kommentare = [];
    for (const v of e.verlauf) {
      if (!v.text && !v.art) continue;
      kommentare.push(`<Comment Guid="${await uuidAus("kommentar|" + e.id + "|" + v.id)}"><Date>${xml(v.iso)}</Date><Author>${xml(v.wer)}</Author>
<Comment>${xml([v.art, v.text].filter(Boolean).join(": "))}</Comment><Viewpoint Guid="${vp}"/></Comment>`);
    }
    const bild = bilder.get(e.id)?.d3;
    const markup = `<?xml version="1.0" encoding="UTF-8"?>
<Markup xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<Topic Guid="${guid}" TopicType="Durchbruch" TopicStatus="${xml(e.status)}">
<Title>${xml(`Durchbruch ${e.nummer}${e.masseText ? " – " + e.masseText : ""}`)}</Title>
<Index>${++index}</Index>
${[e.modell, e.ebene, e.stand, "DBK:" + e.id].filter(Boolean).map((l) => `<Labels>${xml(l)}</Labels>`).join("")}
<CreationDate>${xml(erste?.iso || jetzt)}</CreationDate><CreationAuthor>${xml(erste?.wer || info.autor)}</CreationAuthor>
<ModifiedDate>${jetzt}</ModifiedDate><ModifiedAuthor>${xml(info.autor)}</ModifiedAuthor>
${e.frist ? `<DueDate>${e.frist}T00:00:00Z</DueDate>` : ""}
<Description>${xml(beschreibung)}</Description>
</Topic>
${kommentare.join("\n")}
<Viewpoints Guid="${vp}"><Viewpoint>viewpoint.bcfv</Viewpoint>${bild ? "<Snapshot>snapshot.jpg</Snapshot>" : ""}</Viewpoints>
</Markup>`;
    const k = kamera(e.mitte);
    const blick = `<?xml version="1.0" encoding="UTF-8"?>
<VisualizationInfo Guid="${vp}" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<Components>${e.ifcGuid ? `<Selection><Component IfcGuid="${xml(e.ifcGuid)}"/></Selection>` : ""}<Visibility DefaultVisibility="true"/></Components>
<PerspectiveCamera>${xyz("CameraViewPoint", k.p)}${xyz("CameraDirection", k.r)}${xyz("CameraUpVector", k.up)}<FieldOfView>60</FieldOfView></PerspectiveCamera>
</VisualizationInfo>`;
    dateien[`${guid}/markup.bcf`] = markup;
    dateien[`${guid}/viewpoint.bcfv`] = blick;
    if (bild) dateien[`${guid}/snapshot.jpg`] = Uint8Array.from(atob(bild.bild.split(",")[1]), (c) => c.charCodeAt(0));
  }
  return zipSync(Object.fromEntries(Object.entries(dateien).map(([k, v]) => [k, typeof v === "string" ? strToU8(v) : v])),
    { level: 6 });
}

/** BCF-Zip lesen: [{guid, titel, status, labels, beschreibung, ifcGuids, kommentare: [{guid, datum, autor, text}]}] */
export function bcfLesen(bytes) {
  const dateien = unzipSync(new Uint8Array(bytes));
  const p = new DOMParser();
  const themen = [];
  const kinder = (el, name) => [...(el?.children || [])].filter((c) => c.localName === name);
  const text = (el, name) => kinder(el, name)[0]?.textContent?.trim() || "";
  for (const [pfad, inhalt] of Object.entries(dateien)) {
    if (!/(^|\/)markup\.bcf$/i.test(pfad)) continue;
    const doc = p.parseFromString(strFromU8(inhalt), "application/xml");
    const m = doc.documentElement, topic = kinder(m, "Topic")[0];
    if (!topic) continue;
    const ordner = pfad.replace(/markup\.bcf$/i, "");
    const ifcGuids = [];
    for (const [vp, vi] of Object.entries(dateien)) {
      if (!vp.startsWith(ordner) || !/\.bcfv$/i.test(vp)) continue;
      const v = p.parseFromString(strFromU8(vi), "application/xml");
      for (const c of v.getElementsByTagName("Component")) {
        const g = c.getAttribute("IfcGuid");
        if (g && c.parentElement?.localName === "Selection") ifcGuids.push(g);
      }
    }
    themen.push({
      guid: topic.getAttribute("Guid"), status: topic.getAttribute("TopicStatus") || "",
      titel: text(topic, "Title"), beschreibung: text(topic, "Description"),
      labels: kinder(topic, "Labels").map((l) => l.textContent.trim()), ifcGuids,
      kommentare: kinder(m, "Comment").map((c) => ({ guid: c.getAttribute("Guid"), datum: text(c, "Date"),
        autor: text(c, "Author"), text: text(c, "Comment") })).filter((c) => c.text),
    });
  }
  return themen;
}

/** Status eines BCF-Themas auf eine Projekt-Status-ID abbilden (oder null). */
export function bcfStatusZuordnen(status, projektStatus) {
  const s = String(status || "").trim();
  if (!s) return null;
  const treffer = projektStatus.find((x) => x.id.toLowerCase() === s.toLowerCase() || (x.name || "").toLowerCase() === s.toLowerCase());
  if (treffer) return treffer.id;
  if (BCF_STATUS_FREI.test(s)) return "freigegeben";
  if (BCF_STATUS_ABGELEHNT.test(s)) return "abgelehnt";
  return null;
}
