# -*- coding: utf-8 -*-
"""Sicherung eines S&D-Modells vor jedem Zurückspielen: Excel-Liste, JSON (zum Wiederherstellen) und PDF.

A. Stand dokumentieren – was hatte die Architektur zu welchem Zeitpunkt freigegeben und kommentiert?
B. Wiederherstellen können – je Durchbruch Familie, Typ, Lage, Drehung, Ebenen und alle Exemplar-Parameter.
"""
from __future__ import unicode_literals

import io
import json
import os
import time

import clr
clr.AddReference("System.IO.Compression")
from System.Collections.Generic import List
from System.IO import File, FileMode, FileStream, StreamWriter
from System.IO.Compression import ZipArchive, ZipArchiveMode
from System.Text import UTF8Encoding
from Autodesk.Revit import DB

from . import FUSS_MM

GM = DB.BuiltInCategory.OST_GenericModel


def _xml(s):
    s = "" if s is None else unicode(s)
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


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


def _wert(p):
    if not p.HasValue:
        return None
    st = p.StorageType
    if st == DB.StorageType.String:
        return p.AsString()
    if st == DB.StorageType.Integer:
        return p.AsInteger()
    if st == DB.StorageType.Double:
        return p.AsDouble()                     # interne Einheit (Fuß) – zum Wiederherstellen genau
    if st == DB.StorageType.ElementId:
        e = p.Element.Document.GetElement(p.AsElementId())
        return {"element": e.Name if e is not None else None}
    return None


def _besitzer(d, e):
    if not d.IsWorkshared:
        return ""
    try:
        return DB.WorksharingUtils.GetWorksharingTooltipInfo(d, e.Id).Owner or ""
    except Exception:
        return ""


def daten(d):
    """Alles, was zum Dokumentieren und Wiederherstellen nötig ist – je Durchbruch ein dict."""
    ergebnis = []
    for e in DB.FilteredElementCollector(d).OfCategory(GM).OfClass(DB.FamilyInstance):
        p = e.Location.Point if isinstance(e.Location, DB.LocationPoint) else None
        dreh = e.Location.Rotation if isinstance(e.Location, DB.LocationPoint) else None
        bb = e.get_BoundingBox(None)
        parameter = {}
        for q in e.Parameters:
            if q.IsReadOnly and q.Definition.Name not in ("DBK_ID",):
                continue
            try:
                parameter[q.Definition.Name] = _wert(q)
            except Exception:
                pass
        ebenen = []
        for q in e.Parameters:
            if q.StorageType == DB.StorageType.ElementId and q.HasValue:
                l = d.GetElement(q.AsElementId())
                if isinstance(l, DB.Level):
                    ebenen.append([q.Definition.Name, l.Name, round(l.Elevation * FUSS_MM, 1)])
        m = e.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
        ergebnis.append({
            "element_id": int(str(e.Id.Value)) if hasattr(e.Id, "Value") else e.Id.IntegerValue,
            "unique_id": e.UniqueId, "nummer": (m.AsString() if m else None) or "",
            "familie": e.Symbol.FamilyName, "typ": e.Name,
            "punkt_mm": [round(v * FUSS_MM, 1) for v in (p.X, p.Y, p.Z)] if p else None,
            "drehung_grad": round(dreh * 180.0 / 3.141592653589793, 3) if dreh is not None else None,
            "box_mm": [[round(v * FUSS_MM, 1) for v in (bb.Min.X, bb.Min.Y, bb.Min.Z)],
                       [round(v * FUSS_MM, 1) for v in (bb.Max.X, bb.Max.Y, bb.Max.Z)]] if bb else None,
            "ebenen": ebenen, "besitzer": _besitzer(d, e), "parameter": parameter,
        })
    ergebnis.sort(key=lambda x: (x["nummer"], x["unique_id"]))
    return ergebnis


def _pdf(d, ordner, name):
    """3D-Ansicht, Grundrisse und Bauteilliste des S&D-Modells als ein PDF. Gibt Fehlertext oder None."""
    ansichten = [v for v in DB.FilteredElementCollector(d).OfClass(DB.View)
                 if not v.IsTemplate and v.CanBePrinted and
                 (v.ViewType in (DB.ViewType.FloorPlan, DB.ViewType.ThreeD) or
                  (isinstance(v, DB.ViewSchedule) and v.Name == "S&D Liste"))]
    if not ansichten:
        return "keine druckbaren Ansichten"
    ansichten.sort(key=lambda v: (0 if isinstance(v, DB.ViewSchedule) else 1 if v.ViewType == DB.ViewType.ThreeD else 2, v.Name))
    try:
        opt = DB.PDFExportOptions()
        opt.Combine = True
        opt.FileName = name
        d.Export(ordner, List[DB.ElementId]([v.Id for v in ansichten]), opt)
        return None
    except Exception as e:
        return unicode(e)


def sichern(d, basis, mit_pdf=True):
    """Sicherung des S&D-Modells ``d`` in einen neuen Ordner unter ``basis``. Gibt (Ordner, Anzahl, PDF-Fehler)."""
    stempel = time.strftime("%Y-%m-%d_%H%M%S")
    sicher = "".join(c if c.isalnum() or c in "-_ " else "_" for c in d.Title).strip()
    ordner = os.path.join(basis, sicher, stempel)
    if not os.path.isdir(ordner):
        os.makedirs(ordner)
    alle = daten(d)
    name = "%s_%s" % (sicher, stempel)
    with io.open(os.path.join(ordner, name + ".json"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"modell": d.Title, "pfad": d.PathName, "zeit": time.strftime("%d.%m.%Y %H:%M:%S"),
                            "einheit": "Parameter vom Typ Zahl in internen Einheiten (Fuß); punkt/box in mm",
                            "durchbrueche": alle}, ensure_ascii=False, indent=1))
    kopf = ["Nummer", "DBK_ID", "Familie", "Typ", "Freigabe ARC", "Kommentar ARC", "Änderung", "DBK_Status (alt)",
            "DBK_Kommentar (alt)", "X [mm]", "Y [mm]", "Z [mm]", "Drehung [°]", "Breite X [mm]", "Tiefe Y [mm]",
            "Höhe Z [mm]", "Ebenen", "Bearbeiter", "Element-ID", "UniqueId"]
    zeilen = []
    for x in alle:
        pa = x["parameter"]
        fr = pa.get("DBK_ARC_Freigabe")
        b = x["box_mm"]
        zeilen.append([x["nummer"], pa.get("DBK_ID") or "", x["familie"], x["typ"],
                       "" if fr is None else ("Ja" if fr == 1 else "Nein"), pa.get("DBK_ARC_Kommentar") or "",
                       pa.get("DBK_Aenderung") or "", pa.get("DBK_Status") or "", pa.get("DBK_Kommentar") or ""]
                      + (x["punkt_mm"] or [None, None, None]) + [x["drehung_grad"]]
                      + ([round(b[1][i] - b[0][i], 1) for i in range(3)] if b else [None, None, None])
                      + [", ".join("%s: %s" % (n, l) for n, l, _ in x["ebenen"]), x["besitzer"], x["element_id"],
                         x["unique_id"]])
    excel(os.path.join(ordner, name + ".xlsx"), "S&D Sicherung", kopf, zeilen)
    pdf_fehler = _pdf(d, ordner, name) if mit_pdf else None
    return ordner, len(alle), pdf_fehler
