# -*- coding: utf-8 -*-
"""Kleiner PDF-Schreiber ohne Fremdbibliotheken: A4, Helvetica (normal/fett), Rechtecke, Linien, JPEG-Bilder.

Koordinaten in Punkt (1 pt = 1/72 Zoll), Ursprung **oben links** (y wächst nach unten) – einfacher zum Setzen.
Text in WinAnsi (Umlaute, ß, „“, –, … gehen; anderes wird ersetzt)."""
from __future__ import unicode_literals

from System.IO import File, FileMode, FileStream
from System.Text import Encoding

BREITE, HOEHE = 595.28, 841.89          # A4
_LATIN1 = Encoding.GetEncoding(28591)

# Zeichenbreiten Helvetica (1/1000 em) für 32..126
_W = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
      556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
      556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
      556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
      500, 500, 500, 334, 260, 334, 584]
_WEITERE = {"Ä": 667, "Ö": 778, "Ü": 722, "ä": 556, "ö": 556, "ü": 556, "ß": 611, "é": 556, "è": 556, "–": 556,
            "—": 1000, "„": 333, "“": 333, "”": 333, "‚": 222, "‘": 222, "’": 222, "…": 1000, "·": 278, "•": 350,
            "°": 400, "€": 556, "×": 584, "²": 333, "³": 333, "Ø": 778, "ø": 611}
# WinAnsi: Zeichen außerhalb von Latin-1 auf ihre Codes 0x80–0x9F
_WINANSI = {"€": 0x80, "‚": 0x82, "„": 0x84, "…": 0x85, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95,
            "–": 0x96, "—": 0x97, "™": 0x99}
_ERSATZ = {"✓": "OK", "✗": "x", "→": "->", "←": "<-", "Δ": "d", "●": "•", "○": "o", "≤": "<=", "≥": ">=",
           " ": " ", " ": " ", "\t": "  "}


def _zeichen(text):
    """Text → Latin-1-Zeichenkette mit WinAnsi-Codes."""
    aus = []
    for c in text or "":
        c = _ERSATZ.get(c, c)
        for z in c:
            o = ord(z)
            if z in _WINANSI:
                aus.append(unichr(_WINANSI[z]))
            elif 32 <= o < 127 or 160 <= o < 256:
                aus.append(z)
            else:
                aus.append("?")
    return "".join(aus)


def breite(text, groesse, fett=False):
    """Breite des Textes in Punkt."""
    s = 0
    for c in text or "":
        o = ord(c)
        s += _W[o - 32] if 32 <= o < 127 else _WEITERE.get(c, 556)
    return s * groesse / 1000.0 * (1.06 if fett else 1.0)


def umbrechen(text, max_breite, groesse, fett=False):
    """Zeilen, die in max_breite passen (Absätze bleiben erhalten; überlange Wörter werden getrennt)."""
    zeilen = []
    for absatz in (text or "").replace("\r", "").split("\n"):
        zeile = ""
        for wort in absatz.split(" "):
            versuch = (zeile + " " + wort) if zeile else wort
            if breite(versuch, groesse, fett) <= max_breite:
                zeile = versuch
                continue
            if zeile:
                zeilen.append(zeile)
            while breite(wort, groesse, fett) > max_breite and len(wort) > 1:
                n = len(wort)
                while n > 1 and breite(wort[:n], groesse, fett) > max_breite:
                    n -= 1
                zeilen.append(wort[:n])
                wort = wort[n:]
            zeile = wort
        zeilen.append(zeile)
    return zeilen


def kuerzen(text, max_breite, groesse, fett=False):
    """Einzeilig, mit „…“ gekürzt."""
    text = (text or "").replace("\n", " ")
    if breite(text, groesse, fett) <= max_breite:
        return text
    while text and breite(text + "…", groesse, fett) > max_breite:
        text = text[:-1]
    return text.rstrip() + "…"


def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _f(x):
    return ("%.2f" % x).rstrip("0").rstrip(".")


def _farbe(rgb):
    return " ".join(_f(c / 255.0) for c in rgb)


class Seite(object):
    def __init__(self, dok):
        self.dok, self.befehle, self.bilder = dok, [], set()

    def text(self, x, y, text, groesse=10, fett=False, farbe=(24, 24, 27)):
        """Text mit Grundlinie bei y (von oben)."""
        self.befehle.append("BT /%s %s Tf %s rg %s %s Td (%s) Tj ET" % (
            "F2" if fett else "F1", _f(groesse), _farbe(farbe), _f(x), _f(HOEHE - y), _esc(_zeichen(text))))

    def text_rechts(self, x_rechts, y, text, groesse=10, fett=False, farbe=(24, 24, 27)):
        self.text(x_rechts - breite(text, groesse, fett), y, text, groesse, fett, farbe)

    def absatz(self, x, y, text, max_breite, groesse=10, fett=False, farbe=(24, 24, 27), zeilenabstand=1.35):
        """Umbrochener Text ab Grundlinie y. Gibt das y unter der letzten Zeile."""
        for z in umbrechen(text, max_breite, groesse, fett):
            self.text(x, y, z, groesse, fett, farbe)
            y += groesse * zeilenabstand
        return y

    def rechteck(self, x, y, b, h, fuellung=None, rand=None, linie=0.6):
        """Rechteck mit oberer linker Ecke (x, y)."""
        teile = ["q"]
        if fuellung is not None:
            teile.append("%s rg" % _farbe(fuellung))
        if rand is not None:
            teile.append("%s RG %s w" % (_farbe(rand), _f(linie)))
        op = "B" if fuellung is not None and rand is not None else ("f" if fuellung is not None else "S")
        teile.append("%s %s %s %s re %s Q" % (_f(x), _f(HOEHE - y - h), _f(b), _f(h), op))
        self.befehle.append(" ".join(teile))

    def linie(self, x1, y1, x2, y2, farbe=(212, 212, 216), staerke=0.6):
        self.befehle.append("q %s RG %s w %s %s m %s %s l S Q" % (
            _farbe(farbe), _f(staerke), _f(x1), _f(HOEHE - y1), _f(x2), _f(HOEHE - y2)))

    def bild(self, name, x, y, b, h):
        """Ein mit Dokument.bild_hinzu() geladenes Bild in den Rahmen (x, y, b, h) setzen."""
        self.bilder.add(name)
        self.befehle.append("q %s 0 0 %s %s %s cm /%s Do Q" % (_f(b), _f(h), _f(x), _f(HOEHE - y - h), name))


class Dokument(object):
    def __init__(self, titel=""):
        self.titel, self.seiten, self._bilder = titel, [], {}

    def seite(self):
        s = Seite(self)
        self.seiten.append(s)
        return s

    def bild_hinzu(self, jpeg_bytes, breite_px, hoehe_px):
        """JPEG (.NET byte[]) aufnehmen. Gibt den Namen für Seite.bild()."""
        name = "Im%d" % (len(self._bilder) + 1)
        self._bilder[name] = (jpeg_bytes, breite_px, hoehe_px)
        return name

    def speichern(self, pfad):
        objekte = []                    # Liste aus Teilen: Text (Latin-1) oder byte[]

        def neu(*teile):
            objekte.append(list(teile))
            return len(objekte)

        katalog = neu()                 # Platzhalter, unten gefüllt
        seiten_nr = neu()
        f1 = neu("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = neu("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        bild_nr = {}
        for name, (daten, w, h) in sorted(self._bilder.items()):
            bild_nr[name] = neu("<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                                "/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(daten)),
                                daten, "\nendstream")
        kinder = []
        for s in self.seiten:
            inhalt = "\n".join(s.befehle)          # Texte sind schon umgesetzt (_zeichen in Seite.text)
            n_inhalt = neu("<< /Length %d >>\nstream\n" % len(inhalt), inhalt, "\nendstream")
            xo = " ".join("/%s %d 0 R" % (b, bild_nr[b]) for b in sorted(s.bilder))
            kinder.append(neu("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R "
                              "/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >>%s >> >>"
                              % (seiten_nr, _f(BREITE), _f(HOEHE), n_inhalt, f1, f2,
                                 (" /XObject << %s >>" % xo) if xo else "")))
        objekte[katalog - 1] = ["<< /Type /Catalog /Pages %d 0 R >>" % seiten_nr]
        objekte[seiten_nr - 1] = ["<< /Type /Pages /Kids [%s] /Count %d >>"
                                  % (" ".join("%d 0 R" % k for k in kinder), len(kinder))]
        info = neu("<< /Title (%s) /Producer (DBK) >>" % _esc(_zeichen(self.titel)))

        tmp = pfad + ".tmp"
        fs = FileStream(tmp, FileMode.Create)
        try:
            pos = [0]

            def schreiben(teil):
                b = _LATIN1.GetBytes(teil) if isinstance(teil, type("")) else teil
                fs.Write(b, 0, len(b))
                pos[0] += len(b)
            schreiben("%PDF-1.4\n")
            fs.Write(System_bytes([0x25, 0xE2, 0xE3, 0xCF, 0xD3, 0x0A]), 0, 6)
            pos[0] += 6
            versatz = []
            for i, teile in enumerate(objekte):
                versatz.append(pos[0])
                schreiben("%d 0 obj\n" % (i + 1))
                for t in teile:
                    schreiben(t)
                schreiben("\nendobj\n")
            xref = pos[0]
            schreiben("xref\n0 %d\n0000000000 65535 f \n" % (len(objekte) + 1))
            for v in versatz:
                schreiben("%010d 00000 n \n" % v)
            schreiben("trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%EOF\n"
                      % (len(objekte) + 1, katalog, info, xref))
        finally:
            fs.Close()
        if File.Exists(pfad):
            File.Delete(pfad)           # schlägt fehl, wenn die Datei gerade in einem Betrachter offen ist
        File.Move(tmp, pfad)
        return pfad


def System_bytes(werte):
    from System import Array, Byte
    return Array[Byte]([Byte(v) for v in werte])
