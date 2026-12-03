# -*- coding: utf-8 -*-
"""Sicherung eines S&D-Modells vor jedem Aktualisieren – schlank und schnell: Excel-Liste und JSON.

Gesichert wird, was nur das S&D-Modell hat: die Prüfung der Architektur (Freigabe, Kommentar) und unsere
Kennzeichnung (Änderung, Kennung) – dazu Nummer, Familie, Typ und Lage, um jeden Durchbruch wiederzufinden.
Die Geometrie selbst kommt ohnehin aus unserem Modell.
"""
from __future__ import unicode_literals

import io
import json
import os
import time

import clr
clr.AddReference("System.IO.Compression")
from System.IO import FileMode, FileStream, StreamWriter
from System.IO.Compression import ZipArchive, ZipArchiveMode
from System.Text import UTF8Encoding
from Autodesk.Revit import DB

from . import FUSS_MM, rueckfluss

GM = DB.BuiltInCategory.OST_GenericModel
_G = dict((p[0], p[1]) for p in rueckfluss.PARAMETER + [rueckfluss.PARAMETER_ID] + rueckfluss.PARAMETER_SD)


def _xml(s):
    s = "" if s is None else unicode(s)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _spalte(i):
    s, i = "", i + 1
    while i > 0:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def excel(pfad, blatt, kopf, zeilen):
    """Minimales XLSX (eine Tabelle, Kopf fett und fixiert, Autofilter) – ohne Zusatzbibliothek."""
    def zelle(v, r, c, stil=0):
        ref, st = "%s%d" % (_spalte(c), r), (' s="%d"' % stil) if stil else ""
        if v is None or v == "":
            return ""
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return '<c r="%s"%s><v>%s</v></c>' % (ref, st, v)
        return '<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, st, _xml(v))
    reihen = ['<row r="1">%s</row>' % "".join(zelle(k, 1, c, 1) for c, k in enumerate(kopf))]
    for i, z in enumerate(zeilen):
        reihen.append('<row r="%d">%s</row>' % (i + 2, "".join(zelle(v, i + 2, c) for c, v in enumerate(z))))
    letzte = "%s%d" % (_spalte(len(kopf) - 1), len(zeilen) + 1)
    dateien = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % _xml(blatt[:31]),
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="10"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEFEEE9"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetData>%s</sheetData><autoFilter ref="A1:%s"/></worksheet>' % ("".join(reihen), letzte),
    }
    fs = FileStream(pfad, FileMode.Create)
    try:
        za = ZipArchive(fs, ZipArchiveMode.Create)
        for name, text in dateien.items():
            w = StreamWriter(za.CreateEntry(name).Open(), UTF8Encoding(False))
            w.Write(text)
            w.Close()
        za.Dispose()
    finally:
        fs.Close()


def _text(e, name):
    from System import Guid
    p = e.get_Parameter(Guid(_G[name]))
    return (p.AsString() or "") if p is not None and p.HasValue else ""


def _ja_nein(e):
    from System import Guid
    p = e.get_Parameter(Guid(_G["DBK_ARC_Freigabe"]))
    if p is not None:
        return "" if not p.HasValue else ("Ja" if p.AsInteger() == 1 else "Nein")
    return _text(e, "DBK_Status")                      # erste Fassung: Text


def daten(d):
    """Je Durchbruch die Werte, die nur das S&D-Modell hat – ohne alle Parameter durchzugehen."""
    ergebnis = []
    for e in DB.FilteredElementCollector(d).OfCategory(GM).OfClass(DB.FamilyInstance):
        p = e.Location.Point if isinstance(e.Location, DB.LocationPoint) else None
        m = e.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
        ergebnis.append({
            "nummer": (m.AsString() if m else None) or "", "dbk_id": _text(e, "DBK_ID"),
            "freigabe": _ja_nein(e), "kommentar": _text(e, "DBK_ARC_Kommentar") or _text(e, "DBK_Kommentar"),
            "aenderung": _text(e, "DBK_Aenderung"), "familie": e.Symbol.FamilyName, "typ": e.Name,
            "punkt_mm": [round(v * FUSS_MM) for v in (p.X, p.Y, p.Z)] if p else None,
            "unique_id": e.UniqueId,
        })
    ergebnis.sort(key=lambda x: (x["nummer"], x["unique_id"]))
    return ergebnis


def sichern(d, basis, melden=lambda t, a=None: None):
    """Excel und JSON des S&D-Modells ``d`` in einen neuen Ordner unter ``basis``. Gibt (Ordner, Anzahl)."""
    stempel = time.strftime("%Y-%m-%d_%H%M%S")
    sicher = "".join(c if c.isalnum() or c in "-_ " else "_" for c in d.Title).strip()
    ordner = os.path.join(basis, sicher, stempel)
    if not os.path.isdir(ordner):
        os.makedirs(ordner)
    alle = daten(d)
    name = "%s_%s" % (sicher, stempel)
    with io.open(os.path.join(ordner, name + ".json"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"modell": d.Title, "pfad": d.PathName, "zeit": time.strftime("%d.%m.%Y %H:%M:%S"),
                            "durchbrueche": alle}, ensure_ascii=False, indent=1))
    kopf = ["Nummer", "Freigabe ARC", "Kommentar ARC", "Änderung", "Familie", "Typ", "X [mm]", "Y [mm]", "Z [mm]",
            "DBK_ID", "UniqueId"]
    zeilen = [[x["nummer"], x["freigabe"], x["kommentar"], x["aenderung"], x["familie"], x["typ"]]
              + (x["punkt_mm"] or [None, None, None]) + [x["dbk_id"], x["unique_id"]] for x in alle]
    excel(os.path.join(ordner, name + ".xlsx"), "S&D Sicherung", kopf, zeilen)
    return ordner, len(alle)
