// Terminplan: Prüfrunden als Balken (Einreichen → Frist), darunter je Pflichtrolle ihr Prüfzeitraum,
// Meilensteine als Rauten, Heute-Linie. Keine Abhängigkeiten. Fortschritt aus Entscheidungen bzw. Freigaben.
//
// daten = { heute, runden: [{ id, name, stand, firma, person, start, frist, anzahl, frei, abgelehnt, entfallen,
//           ueberfaellig, erledigt, rollen: [{ rolle, name, frist, eigeneFrist, gesamt, entschieden, abgelehnt,
//           ueberfaellig }] }], meilensteine: [{ id, name, datum, firma }] }
// aktionen = { runde(id), rolle(id, rolle), frist(id, rolle|null, datum|null), meilenstein(id|null) }

const TAG = 86400000;
const tage = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / TAG);
const plus = (d, n) => new Date(Date.parse(d) + n * TAG).toISOString().slice(0, 10);
const deDatum = (d) => (d ? new Date(d).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" }) : "");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const MASSSTAB = { tage: 34, wochen: 14, monate: 4 };

function kalenderwoche(d) {
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
  return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / TAG + 1) / 7);
}

export function terminplanZeichnen(ziel, daten, aktionen, px = MASSSTAB.wochen) {
  const { heute, runden, meilensteine } = daten;
  const termine = [heute, ...runden.flatMap((r) => [r.start, r.frist, ...r.rollen.map((x) => x.frist)]), ...meilensteine.map((m) => m.datum)]
    .filter(Boolean).sort();
  let von = plus(termine[0], -4), bis = plus(termine.at(-1), 12);
  if (tage(von, bis) < 42) bis = plus(von, 42);
  const n = tage(von, bis), breite = n * px;
  const x = (d) => tage(von, d) * px;

  // Kopf: Monate, Wochen (und Tage bei großem Maßstab)
  const monate = [], wochen = [], tageZeile = [];
  for (let i = 0; i <= n; i++) {
    const d = new Date(Date.parse(von) + i * TAG);
    if (d.getUTCDate() === 1 || i === 0) {
      monate.push(`<div class="tp-monat" style="left:${i * px}px">${d.toLocaleDateString("de-DE", { month: "long", year: "numeric", timeZone: "UTC" })}</div>`);
    }
    if (d.getUTCDay() === 1 && px * 7 >= 36) wochen.push(`<div class="tp-woche" style="left:${i * px}px">KW ${kalenderwoche(d)}</div>`);
    if (px >= 24) tageZeile.push(`<div class="tp-tag ${d.getUTCDay() % 6 === 0 ? "we" : ""}" style="left:${i * px}px;width:${px}px">${d.getUTCDate()}</div>`);
  }
  // Wochenenden schattieren (ab Wochen-Maßstab)
  const wochenenden = px >= 10 ? Array.from({ length: n }, (_, i) => i)
    .filter((i) => new Date(Date.parse(von) + i * TAG).getUTCDay() === 6)
    .map((i) => `<div class="tp-we" style="left:${i * px}px;width:${2 * px}px"></div>`).join("") : "";

  const balken = (start, ende, klasse, anteil, text, titel, daten) => {
    const offen = !ende;
    const e = ende || heute;
    const l = x(start), w = Math.max(x(e) - l, 6);
    return `<div class="tp-balken ${klasse} ${offen ? "ohne-frist" : ""}" style="left:${l}px;width:${w}px" title="${esc(titel)}" ${daten}>
      <div class="tp-fuell" style="width:${Math.round(anteil * 100)}%"></div><span>${esc(text)}</span></div>`;
  };

  const zeilen = [];
  zeilen.push(`<div class="tp-zeile tp-ms-zeile"><div class="tp-name"><b>Meilensteine</b>
      <button class="tp-klein" data-tp-ms-neu title="Neuen Meilenstein setzen">+ Meilenstein</button></div>
    <div class="tp-spur">${meilensteine.map((m) => `<div class="tp-raute" style="left:${x(m.datum)}px" data-tp-ms="${esc(m.id)}"
      title="${esc(m.name)} · ${deDatum(m.datum)} (${esc(m.firma)}) – klicken zum Ändern"><i></i><span>${esc(m.name)}</span></div>`).join("")}</div></div>`);
  if (!runden.length) zeilen.push(`<div class="tp-zeile"><div class="tp-name p-klein">Noch keine Prüfrunde.</div><div class="tp-spur"></div></div>`);
  for (const r of runden) {
    const anteil = r.anzahl - r.entfallen > 0 ? r.frei / (r.anzahl - r.entfallen) : 0;
    const klasse = r.erledigt ? "erledigt" : r.ueberfaellig ? "ueberfaellig" : "";
    zeilen.push(`<div class="tp-zeile tp-runde ${klasse}">
      <div class="tp-name" data-tp-runde="${esc(r.id)}" title="Klick: nur Durchbrüche dieser Runde in der Liste">
        <b>${esc(r.name)}</b><span class="p-klein">${esc([r.stand, r.firma].filter(Boolean).join(" · "))}</span>
        <label class="tp-frist" title="Frist der Runde – jede Rolle darf sie setzen">Frist
          <input type="date" value="${r.frist || ""}" data-tp-frist="${esc(r.id)}"></label></div>
      <div class="tp-spur">${balken(r.start, r.frist, "runde " + klasse, anteil, `${r.frei}/${r.anzahl - r.entfallen} frei${r.abgelehnt ? ` · ${r.abgelehnt} abgelehnt` : ""}`,
        `${r.name}: eingereicht ${deDatum(r.start)}${r.person ? " von " + r.person : ""}, Frist ${r.frist ? deDatum(r.frist) : "keine"} – ${r.frei} von ${r.anzahl - r.entfallen} freigegeben`,
        `data-tp-runde="${esc(r.id)}"`)}</div></div>`);
    for (const x2 of r.rollen) {
      const a = x2.gesamt ? x2.entschieden / x2.gesamt : 0;
      const k = x2.gesamt && x2.entschieden === x2.gesamt ? "erledigt" : x2.ueberfaellig ? "ueberfaellig" : "";
      zeilen.push(`<div class="tp-zeile tp-rolle ${k}">
        <div class="tp-name" data-tp-runde="${esc(r.id)}" data-tp-rolle="${esc(x2.rolle)}" title="Klick: was ${esc(x2.name)} in dieser Runde noch prüfen muss">
          <span>${esc(x2.name)}</span>
          <label class="tp-frist" title="${x2.eigeneFrist ? "Eigene Frist dieser Rolle (leer = wie die Runde)" : "Frist wie die Runde – eigene Frist für diese Rolle setzen"}">
            <input type="date" value="${x2.eigeneFrist ? x2.frist : ""}" data-tp-frist="${esc(r.id)}" data-tp-frist-rolle="${esc(x2.rolle)}"
              class="${x2.eigeneFrist ? "" : "wie-runde"}"></label></div>
        <div class="tp-spur">${balken(r.start, x2.frist, "rolle " + k, a, `${x2.entschieden}/${x2.gesamt}${x2.abgelehnt ? ` · ${x2.abgelehnt} abgelehnt` : ""}`,
          `${x2.name}: ${x2.entschieden} von ${x2.gesamt} entschieden, Frist ${x2.frist ? deDatum(x2.frist) : "keine"}${x2.ueberfaellig ? " – überfällig" : ""}`,
          `data-tp-runde="${esc(r.id)}" data-tp-rolle="${esc(x2.rolle)}"`)}</div></div>`);
    }
  }

  const linien = [`<div class="tp-heute" style="left:${x(heute)}px" title="Heute ${deDatum(heute)}"><span>heute</span></div>`,
    ...meilensteine.map((m) => `<div class="tp-ms-linie" style="left:${x(m.datum)}px"></div>`)].join("");
  ziel.innerHTML = `<div class="tp-raster" style="--spur:${breite}px">
    <div class="tp-zeile tp-kopf"><div class="tp-name"></div><div class="tp-spur">${monate.join("")}${wochen.join("")}${tageZeile.join("")}</div></div>
    <div class="tp-koerper"><div class="tp-ueber">${wochenenden}${linien}</div>${zeilen.join("")}</div></div>`;

  // Beim ersten Zeichnen: heute ins Bild rücken
  if (!ziel.dataset.gescrollt) {
    ziel.scrollLeft = Math.max(0, x(heute) - ziel.clientWidth * 0.35);
    ziel.dataset.gescrollt = "1";
  }
  ziel.querySelectorAll("[data-tp-runde]").forEach((el) => {
    el.onclick = (ev) => {
      if (ev.target.closest("input, label.tp-frist")) return;
      if (el.dataset.tpRolle) aktionen.rolle(el.dataset.tpRunde, el.dataset.tpRolle);
      else aktionen.runde(el.dataset.tpRunde);
    };
  });
  ziel.querySelectorAll("[data-tp-frist]").forEach((inp) => {
    inp.onchange = () => aktionen.frist(inp.dataset.tpFrist, inp.dataset.tpFristRolle || null, inp.value || null);
  });
  ziel.querySelectorAll("[data-tp-ms]").forEach((el) => { el.onclick = () => aktionen.meilenstein(el.dataset.tpMs); });
  ziel.querySelector("[data-tp-ms-neu]").onclick = () => aktionen.meilenstein(null);
}
