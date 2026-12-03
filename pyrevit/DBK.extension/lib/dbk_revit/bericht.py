# -*- coding: utf-8 -*-
"""Prüfbericht als PDF: vorn Zusammenfassung und Liste aller Durchbrüche mit Freigabe, danach je Durchbruch eine halbe
A4-Seite mit Nummer, Freigabe der Architektur, Kommentar und Änderung. Grundlage ist der aktuelle Abgleich
(Unstimmigkeiten-Fenster)."""
from __future__ import unicode_literals

import time

from Autodesk.Revit import DB

from . import closedbim
from .pdf import BREITE, HOEHE, Dokument, kuerzen, umbrechen

RAND = 42
TEXT, GRAU, LINIE = (24, 24, 27), (113, 113, 122), (228, 228, 231)
STATUS = {                                      # (Text, Schrift, Hintergrund)
    "frei": ("Freigegeben", (59, 109, 17), (227, 239, 214)),
    "nicht": ("Nicht freigegeben", (163, 45, 45), (250, 228, 228)),
    "offen": ("Noch nicht geprüft", (82, 82, 91), (237, 237, 240)),
    "fehlt": ("Nicht im S&D-Modell", (133, 79, 11), (250, 238, 218)),
}


def _status(z):
    if z.arc is None:
        return "fehlt"
    return "offen" if z.freigabe_arc is None else ("frei" if z.freigabe_arc else "nicht")


def _ebene(e):
    if e is None:
        return ""
    d = e.Document
    for i in closedbim.ebenen_von(e):
        l = d.GetElement(i)
        if isinstance(l, DB.Level):
            return l.Name
    return ""


def _marke(s, x, y, status, rechts=False):
    text, schrift, grund = STATUS[status]
    from .pdf import breite
    b = breite(text, 9, True) + 14
    if rechts:
        x -= b
    s.rechteck(x, y, b, 17, fuellung=grund)
    s.text(x + 7, y + 12, text, 9, True, schrift)


def erstellen(zeilen, pfad, unser_modell, sd_modell):
    """PDF schreiben. zeilen: Abgleich-Zeilen (closedbim.Zeile). Gibt den Pfad."""
    zeilen = sorted(zeilen, key=lambda z: closedbim._natuerlich(z.nummer))
    stand = time.strftime("%d.%m.%Y %H:%M")
    d = Dokument("Prüfbericht Schlitze & Durchbrüche – %s" % sd_modell)
    breite_inhalt = BREITE - 2 * RAND

    def kopf(s, titel):
        s.text(RAND, RAND + 12, titel, 16, True)
        s.text(RAND, RAND + 30, "S&D-Modell: %s   ·   Unser Modell: %s   ·   Stand: %s"
               % (kuerzen(sd_modell, 190, 9), kuerzen(unser_modell, 150, 9), stand), 9, False, GRAU)
        s.linie(RAND, RAND + 40, BREITE - RAND, RAND + 40)
        return RAND + 58

    # ---------------------------------------------------------------- Seite 1: Zusammenfassung + Liste
    s = d.seite()
    y = kopf(s, "Prüfbericht Schlitze & Durchbrüche")
    zahl = dict((k, sum(1 for z in zeilen if _status(z) == k)) for k in STATUS)
    kacheln = [("Durchbrüche", len(zeilen), TEXT), ("freigegeben", zahl["frei"], STATUS["frei"][1]),
               ("nicht freigegeben", zahl["nicht"], STATUS["nicht"][1]), ("noch nicht geprüft", zahl["offen"], GRAU),
               ("nicht im S&D-Modell", zahl["fehlt"], STATUS["fehlt"][1])]
    kb = (breite_inhalt - 4 * 8) / 5.0
    for i, (text, n, farbe) in enumerate(kacheln):
        x = RAND + i * (kb + 8)
        s.rechteck(x, y, kb, 52, fuellung=(250, 250, 249), rand=LINIE)
        s.text(x + 10, y + 27, "%d" % n, 20, True, farbe)
        s.text(x + 10, y + 43, text, 8.5, False, GRAU)
    y += 72

    spalten = [("Nummer", 78), ("Freigabe", 92), ("Änderung", 120), ("Kommentar der Architektur", None)]
    rest = breite_inhalt - sum(b for _, b in spalten if b)
    spalten = [(n, b or rest) for n, b in spalten]

    def tabellenkopf(s, y):
        s.rechteck(RAND, y, breite_inhalt, 18, fuellung=(244, 244, 245))
        x = RAND + 6
        for n, b in spalten:
            s.text(x, y + 12.5, n, 8.5, True, GRAU)
            x += b
        return y + 18

    y = tabellenkopf(s, y)
    for i, z in enumerate(zeilen):
        if y > HOEHE - RAND - 30:
            s = d.seite()
            y = tabellenkopf(s, kopf(s, "Prüfbericht – Übersicht"))
        if i % 2:
            s.rechteck(RAND, y, breite_inhalt, 16, fuellung=(250, 250, 249))
        st = _status(z)
        werte = [z.nummer, STATUS[st][0], closedbim._text(z.arc, closedbim.AENDERUNG_GUID) if z.arc else "",
                 z.kommentar_arc]
        x = RAND + 6
        for j, ((_, b), w) in enumerate(zip(spalten, werte)):
            farbe = STATUS[st][1] if j == 1 else TEXT
            s.text(x, y + 11.5, kuerzen(w, b - 10, 8.5, j == 0), 8.5, j == 0, farbe)
            x += b
        y += 16

    # ---------------------------------------------------------------- je Durchbruch eine halbe Seite
    halb = (HOEHE - 2 * RAND - 16) / 2.0
    for i, z in enumerate(zeilen):
        if i % 2 == 0:
            s = d.seite()
            s.text(RAND, RAND - 14, "Prüfbericht Schlitze & Durchbrüche – %s" % kuerzen(sd_modell, 300, 8), 8, False, GRAU)
        oben = RAND + (i % 2) * (halb + 16)
        s.rechteck(RAND, oben, breite_inhalt, halb, rand=LINIE)
        st = _status(z)
        s.rechteck(RAND, oben, 5, halb, fuellung=STATUS[st][1])          # farbiger Rand links
        x, y = RAND + 22, oben + 34
        s.text(x - 2, y, "Durchbruch %s" % z.nummer, 17, True)
        _marke(s, BREITE - RAND - 16, y - 13, st, rechts=True)
        y += 22
        e = z.unser if z.unser is not None else z.arc
        felder = [
            ("Familie / Typ", closedbim._typname(e)),
            ("Ebene", _ebene(e)),
            ("Änderung (im S&D-Modell)", (closedbim._text(z.arc, closedbim.AENDERUNG_GUID) if z.arc else "") or "–"),
            ("Abgleich mit unserem Modell", z.ergebnis.replace("✓ ", "")),
            ("Freigabe bei uns", z.f_uns or "–"),
        ]
        for name, wert in felder:
            s.text(x, y, name, 8.5, False, GRAU)
            s.text(x + 150, y, kuerzen(wert, breite_inhalt - 190, 10), 10)
            y += 17
        y += 8
        s.linie(x, y, BREITE - RAND - 16, y)
        y += 20
        s.text(x, y, "Kommentar der Architektur", 8.5, True, GRAU)
        y += 16
        zeilen_k = umbrechen(z.kommentar_arc or "–", breite_inhalt - 44, 10.5)
        platz = int((oben + halb - 18 - y) // 14.5) + 1
        if len(zeilen_k) > platz:
            zeilen_k = zeilen_k[:platz - 1] + [kuerzen(zeilen_k[platz - 1] + " …", breite_inhalt - 44, 10.5)]
        for t in zeilen_k:
            s.text(x, y, t, 10.5)
            y += 14.5

    n = len(d.seiten)
    for k, s in enumerate(d.seiten):
        s.text_rechts(BREITE - RAND, HOEHE - 22, "Seite %d von %d" % (k + 1, n), 8, False, GRAU)
    return d.speichern(pfad)
