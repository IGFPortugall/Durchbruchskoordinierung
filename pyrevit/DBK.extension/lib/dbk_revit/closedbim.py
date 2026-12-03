# -*- coding: utf-8 -*-
"""Closed BIM in Revit: S&D-Modell für die Architektur exportieren, ihre Prüfung zurückholen, Änderungen zurückspielen.

Jedes Fachmodell (HLS, ELT, …) hat sein eigenes S&D-Modell; alle nutzen dasselbe Werkzeug.

  1. **S&D exportieren** – Durchbrüche (Allgemeines Modell) einer 3D-Ansicht samt ihren Ebenen in ein eigenes Revit-
     Projekt kopieren: gleiche interne und gemeinsame Koordinaten, je Ebene ein Grundriss, eine 3D-Ansicht, eine
     Bauteilliste „S&D Liste“. Parameter: ``DBK_ID`` (UniqueId unseres Originals), ``DBK_ARC_Freigabe`` (Ja/Nein,
     leer = noch nicht geprüft), ``DBK_ARC_Kommentar``, ``DBK_Aenderung`` (Neu / Geändert … / unverändert).
  2. **S&D abgleichen** – das S&D-Modell der Architektur ist bei uns verknüpft. Zuordnung über ``DBK_ID`` (sonst Lage),
     Vergleich von Lage, Größe, Typ und der Prüfwerte; Übernahme von Freigabe und Kommentar in unser Modell.
  3. **S&D zurückspielen** – Verknüpfung neu laden, alles übernehmen, neu exportieren **in dieselbe Datei** (im
     ACC-Ordner des Desktop Connectors = nächste Version derselben Datei). Unveränderte behalten die Prüfung der
     Architektur, geänderte und neue sind markiert.
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import shutil
import tempfile
import time

from System import Guid
from System.Collections.Generic import List
from Autodesk.Revit import DB

from . import FUSS_MM
from . import einstellungen, rueckfluss
from .sammeln import eid

GM = DB.BuiltInCategory.OST_GenericModel
_G = dict((p[0], Guid(p[1])) for p in rueckfluss.PARAMETER + [rueckfluss.PARAMETER_ID] + rueckfluss.PARAMETER_SD)
ID_GUID, FREIGABE_GUID = _G["DBK_ID"], _G["DBK_ARC_Freigabe"]
KOMMENTAR_GUID, AENDERUNG_GUID = _G["DBK_ARC_Kommentar"], _G["DBK_Aenderung"]
ALT_STATUS_GUID, ALT_KOMMENTAR_GUID = _G["DBK_Status"], _G["DBK_Kommentar"]     # erste Fassung des Exports
PARAM_EXPORT = rueckfluss.PARAMETER_SD + [rueckfluss.PARAMETER_ID]
PARAM_UNS = rueckfluss.PARAMETER_SD[:2]
MERKER = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DBK", "closedbim.json")


# ------------------------------------------------------------------ Hilfen

class _Warnungen(DB.IFailuresPreprocessor):
    """Warnungen beim Kopieren (doppelte Namen, Ebenen …) still übergehen."""

    def PreprocessFailures(self, fa):
        for f in fa.GetFailureMessages():
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                fa.DeleteWarning(f)
        return DB.FailureProcessingResult.Continue


class _Typen(DB.IDuplicateTypeNamesHandler):
    def OnDuplicateTypeNamesFound(self, args):
        return DB.DuplicateTypeAction.UseDestinationTypes


def _transaktion(doc, name):
    t = DB.Transaction(doc, name)
    o = t.GetFailureHandlingOptions()
    o.SetFailuresPreprocessor(_Warnungen())
    t.SetFailureHandlingOptions(o)
    return t


def _merker(doc, wert=None):
    """Letzter Export je Modell (Ansicht, Datei) – nur auf diesem Rechner."""
    alle = {}
    if os.path.isfile(MERKER):
        try:
            with io.open(MERKER, encoding="utf-8") as f:
                alle = json.load(f)
        except Exception:
            alle = {}
    k = einstellungen.dokument_schluessel(doc)
    if wert is None:
        return alle.get(k) or {}
    alle[k] = dict(alle.get(k) or {}, **wert)
    if not os.path.isdir(os.path.dirname(MERKER)):
        os.makedirs(os.path.dirname(MERKER))
    with io.open(MERKER, "w", encoding="utf-8") as f:
        f.write(json.dumps(alle, ensure_ascii=False, indent=1))
    return alle[k]


def ansichten_3d(doc):
    return sorted((v for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D) if not v.IsTemplate),
                  key=lambda v: v.Name)


def sd_in_ansicht(doc, ansicht):
    """Sichtbare Durchbrüche der Ansicht: Exemplare der Kategorie Allgemeines Modell (ohne Verknüpfungen)."""
    return [e for e in DB.FilteredElementCollector(doc, ansicht.Id).OfCategory(GM).OfClass(DB.FamilyInstance)]


def _schluessel(e):
    """Lage + Typ – findet nach dem Kopieren zu jedem Original seine Kopie (gleiche interne Koordinaten)."""
    p = e.Location.Point if isinstance(e.Location, DB.LocationPoint) else e.get_BoundingBox(None).Min
    return (e.Symbol.FamilyName, e.Name, int(round(p.X * FUSS_MM)), int(round(p.Y * FUSS_MM)), int(round(p.Z * FUSS_MM)))


def nummer(e):
    m = e.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
    return (m.AsString() if m else None) or str(eid(e.Id))


def ebenen_von(e):
    """Alle Ebenen, auf die der Durchbruch verweist (Basis und obere Ebene, gleich unter welchem Parameter)."""
    doc = e.Document
    ids = [e.LevelId]
    for p in e.Parameters:
        if p.StorageType == DB.StorageType.ElementId and p.HasValue:
            i = p.AsElementId()
            if i != DB.ElementId.InvalidElementId and isinstance(doc.GetElement(i), DB.Level):
                ids.append(i)
    return [i for i in ids if i != DB.ElementId.InvalidElementId]


def _text(e, guid):
    p = e.get_Parameter(guid) if e is not None else None
    return (p.AsString() or "").strip() if p is not None and p.HasValue else ""


def freigabe(e):
    """True = freigegeben, False = nicht freigegeben, None = noch nicht geprüft (Ja/Nein leer)."""
    if e is None:
        return None
    p = e.get_Parameter(FREIGABE_GUID)
    if p is not None:
        return (p.AsInteger() == 1) if p.HasValue else None
    alt = _text(e, ALT_STATUS_GUID).lower()            # erste Fassung: Text in DBK_Status
    if not alt:
        return None
    return "frei" in alt and "nicht" not in alt


def kommentar(e):
    if e is None:
        return ""
    return _text(e, KOMMENTAR_GUID) if e.get_Parameter(KOMMENTAR_GUID) is not None else _text(e, ALT_KOMMENTAR_GUID)


def ja_nein(w):
    return "" if w is None else ("Ja" if w else "Nein")


# ------------------------------------------------------------------ Welches S&D-Modell?

def _sd_ids(d):
    ids = [_text(e, ID_GUID) for e in DB.FilteredElementCollector(d).OfCategory(GM).OfClass(DB.FamilyInstance)]
    return [i for i in ids if i]


def sd_quellen(doc, unsere=None, nur_geoeffnet=False):
    """S&D-Modelle mit Durchbrüchen (DBK_ID): geöffnete Modelle und geladene Verknüpfungen.

    [(Bezeichnung, Dokument, geöffnet?, Anzahl, davon aus diesem Modell)] – jedes Fachmodell hat sein eigenes
    S&D-Modell; „davon aus diesem Modell“ zeigt, welches zu uns gehört. Ein geöffnetes Modell ist in Revit als
    Verknüpfung ausgeladen – deshalb beides."""
    uids = set(e.UniqueId for e in (unsere or []))
    ergebnis, gesehen = [], set()
    for d in doc.Application.Documents:
        if d.IsLinked or d.IsFamilyDocument or d.Equals(doc):
            continue
        ids = _sd_ids(d)
        if ids:
            gesehen.add(d.Title)
            ergebnis.append(("%s  (geöffnet)" % d.Title, d, True, len(ids), sum(1 for i in ids if i in uids)))
    if not nur_geoeffnet:
        for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
            ld = li.GetLinkDocument()
            if ld is None or ld.Title in gesehen:
                continue
            ids = _sd_ids(ld)
            if ids:
                gesehen.add(ld.Title)
                ergebnis.append(("%s  (Verknüpfung)" % ld.Title, ld, False, len(ids), sum(1 for i in ids if i in uids)))
    ergebnis.sort(key=lambda x: (-x[4], not x[2]))
    return ergebnis


# ------------------------------------------------------------------ 1. Export

def _hat_ansichtstypen(doc):
    familien = set(x.ViewFamily for x in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType))
    return DB.ViewFamily.FloorPlan in familien and DB.ViewFamily.ThreeDimensional in familien


def _liste_anlegen(neu):
    """Bauteilliste „S&D Liste“: Nummer, Familie und Typ, Änderung, Freigabe, Kommentar, Kennung."""
    s = DB.ViewSchedule.CreateSchedule(neu, neu.Settings.Categories.get_Item(GM).Id)
    s.Name = "S&D Liste"
    d = s.Definition
    felder = {}
    eingebaut = {DB.ElementId(DB.BuiltInParameter.ALL_MODEL_MARK): "0",
                 DB.ElementId(DB.BuiltInParameter.ELEM_FAMILY_AND_TYPE_PARAM): "1"}
    reihenfolge = ["DBK_Aenderung", "DBK_ARC_Freigabe", "DBK_ARC_Kommentar", "DBK_ID"]
    for sf in d.GetSchedulableFields():
        pid = sf.ParameterId
        for k, v in eingebaut.items():
            if pid == k:
                felder[v] = sf
        el = neu.GetElement(pid)
        if isinstance(el, DB.SharedParameterElement) and el.Name in reihenfolge:
            felder[str(2 + reihenfolge.index(el.Name))] = sf
    for k in sorted(felder):
        d.AddField(felder[k])


def exportieren(doc, ansicht, pfad, melden=lambda t: None, werte=None):
    """Durchbrüche der 3D-Ansicht in ein neues Revit-Projekt kopieren und unter ``pfad`` speichern.

    werte: {UniqueId unseres Durchbruchs: {"freigabe": True/False/None, "kommentar", "aenderung"}} – beim Zurückspielen.
    Ist ``pfad`` schon vorhanden (z. B. verknüpft), wird die Datei ersetzt – im ACC-Ordner = nächste Version."""
    app = doc.Application
    quellen = sd_in_ansicht(doc, ansicht)
    if not quellen:
        raise ValueError("In der Ansicht „%s“ ist kein Durchbruch (Allgemeines Modell) sichtbar." % ansicht.Name)
    ebenen = {}
    for e in quellen:
        for i in ebenen_von(e):
            ebenen[eid(i)] = i
    melden("Neues Projekt …")
    neu = app.NewProjectDocument(DB.UnitSystem.Metric)          # leer: nur unsere Durchbrüche
    if not _hat_ansichtstypen(neu):
        neu.Close(False)
        neu = app.NewProjectDocument(app.DefaultProjectTemplate)
    tmp = os.path.join(tempfile.mkdtemp(prefix="dbk_sd_"), os.path.basename(pfad))
    try:
        alte_ebenen = [l.Id for l in DB.FilteredElementCollector(neu).OfClass(DB.Level)]
        with _transaktion(neu, "DBK: Parameter und Koordinaten") as t:
            t.Start()
            rueckfluss.parameter_sicherstellen(neu, [neu.Settings.Categories.get_Item(GM)], PARAM_EXPORT)
            # Gemeinsame Koordinaten wie im Fachmodell – Verknüpfen „Gemeinsame Koordinaten“ passt dann auch
            neu.ActiveProjectLocation.SetProjectPosition(DB.XYZ.Zero, doc.ActiveProjectLocation.GetProjectPosition(DB.XYZ.Zero))
            t.Commit()
        melden("%d Durchbrüche und %d Ebenen kopieren …" % (len(quellen), len(ebenen)))
        ids = List[DB.ElementId](list(ebenen.values()) + [e.Id for e in quellen])
        opt = DB.CopyPasteOptions()
        opt.SetDuplicateTypeNamesHandler(_Typen())
        with _transaktion(neu, "DBK: S&D kopieren") as t:
            t.Start()
            kopiert = DB.ElementTransformUtils.CopyElements(doc, ids, neu, DB.Transform.Identity, opt)
            t.Commit()
        kopien = [neu.GetElement(i) for i in kopiert]
        neue_ebenen = [k for k in kopien if isinstance(k, DB.Level)]
        original = {}
        for e in quellen:                       # deckungsgleiche Durchbrüche: der Reihe nach zuordnen
            original.setdefault(_schluessel(e), []).append(e)
        melden("Kennung, Prüfwerte, Ansichten …")
        with _transaktion(neu, "DBK: Kennung, Ansichten") as t:
            t.Start()
            zugeordnet = 0
            for k in kopien:
                if not isinstance(k, DB.FamilyInstance):
                    continue
                liste = original.get(_schluessel(k)) or []
                if not liste:
                    continue
                uid = liste.pop(0).UniqueId
                k.get_Parameter(ID_GUID).Set(uid)
                zugeordnet += 1
                w = (werte or {}).get(uid) or {"aenderung": "Neu"}
                if w.get("freigabe") is not None:
                    k.get_Parameter(FREIGABE_GUID).Set(1 if w["freigabe"] else 0)
                if w.get("kommentar"):
                    k.get_Parameter(KOMMENTAR_GUID).Set(w["kommentar"])
                if w.get("aenderung"):
                    k.get_Parameter(AENDERUNG_GUID).Set(w["aenderung"])
            for i in alte_ebenen:               # Ebenen der leeren Vorlage entfernen (samt Ansichten)
                try:
                    neu.Delete(i)
                except Exception:
                    pass
            vft_plan = next(x for x in DB.FilteredElementCollector(neu).OfClass(DB.ViewFamilyType)
                            if x.ViewFamily == DB.ViewFamily.FloorPlan)
            vft_3d = next(x for x in DB.FilteredElementCollector(neu).OfClass(DB.ViewFamilyType)
                          if x.ViewFamily == DB.ViewFamily.ThreeDimensional)
            for l in sorted(neue_ebenen, key=lambda l: l.Elevation):
                v = DB.ViewPlan.Create(neu, vft_plan.Id, l.Id)
                v.ViewTemplateId = DB.ElementId.InvalidElementId
                try:
                    v.Name = l.Name
                except Exception:
                    v.Name = "%s (S&D)" % l.Name
            v3 = DB.View3D.CreateIsometric(neu, vft_3d.Id)
            v3.ViewTemplateId = DB.ElementId.InvalidElementId
            v3.Name = "S&D 3D"
            try:
                _liste_anlegen(neu)
            except Exception:
                pass                            # Liste ist Zugabe – Export nicht daran scheitern lassen
            t.Commit()
        melden("Speichern …")
        so = DB.SaveAsOptions()
        so.OverwriteExistingFile = True
        neu.SaveAs(tmp, so)
    finally:
        neu.Close(False)
    # Erst fertig speichern, dann ersetzen: eine verknüpfte bzw. im ACC-Ordner liegende Datei bekommt so eine neue Version
    try:
        shutil.copyfile(tmp, pfad)
    finally:
        shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    _merker(doc, {"ansicht": ansicht.Name, "datei": pfad, "zeit": time.strftime("%d.%m.%Y %H:%M"), "anzahl": len(quellen)})
    return {"anzahl": len(quellen), "zugeordnet": zugeordnet, "ebenen": len(neue_ebenen), "pfad": pfad}


# ------------------------------------------------------------------ 2. Abgleich

def _mitte_groesse(e):
    bb = e.get_BoundingBox(None)
    if bb is None:
        return None, None
    lo, hi = bb.Min, bb.Max
    mitte = [(a + b) / 2.0 * FUSS_MM for a, b in ((lo.X, hi.X), (lo.Y, hi.Y), (lo.Z, hi.Z))]
    groesse = [(b - a) * FUSS_MM for a, b in ((lo.X, hi.X), (lo.Y, hi.Y), (lo.Z, hi.Z))]
    return mitte, groesse


class Zeile(object):
    """Eine Zeile der Abgleich-Liste (Attribute werden im Fenster angezeigt)."""

    def __init__(self, unser, arc, toleranz_mm=10):
        self.unser, self.arc = unser, arc
        self.nummer = nummer(unser) if unser is not None else nummer(arc)
        self.typ = (unser or arc).Symbol.FamilyName
        self.freigabe_arc, self.kommentar_arc = freigabe(arc), kommentar(arc)
        self.d_lage = self.d_groesse = ""
        self.geometrie_ok = False
        self.aenderung = "Neu"
        teile = []
        if unser is not None and arc is not None:
            m1, g1 = _mitte_groesse(unser)
            m2, g2 = _mitte_groesse(arc)
            dl = max(abs(a - b) for a, b in zip(m1, m2)) if m1 and m2 else None
            dg = max(abs(a - b) for a, b in zip(g1, g2)) if g1 and g2 else None
            self.d_lage = "%d" % round(dl) if dl is not None else "?"
            self.d_groesse = "%d" % round(dg) if dg is not None else "?"
            if dl is None or dl > toleranz_mm:
                teile.append("Lage %s mm" % self.d_lage)
            if dg is None or dg > toleranz_mm:
                teile.append("Größe %s mm" % self.d_groesse)
            if (unser.Symbol.FamilyName, unser.Name) != (arc.Symbol.FamilyName, arc.Name):
                teile.append("Typ")
            self.geometrie_ok = not teile
            self.aenderung = "unverändert" if self.geometrie_ok else "Geändert: " + ", ".join(teile)
        self.teile = teile
        self.aktualisieren()

    def aktualisieren(self):
        """Prüfwerte bei uns neu lesen und das Ergebnis bilden."""
        self.freigabe_uns, self.kommentar_uns = freigabe(self.unser), kommentar(self.unser)
        self.f_arc, self.f_uns = ja_nein(self.freigabe_arc), ja_nein(self.freigabe_uns)
        neu = []
        if self.unser is not None and self.arc is not None:
            if self.freigabe_arc is not None and self.freigabe_arc != self.freigabe_uns:
                neu.append("Freigabe" if self.freigabe_arc else "Ablehnung")
            if self.kommentar_arc and self.kommentar_arc != self.kommentar_uns:
                neu.append("Kommentar")
        self.neu_von_arc = neu
        if self.unser is None:
            self.ergebnis, self.synchron = "nur im S&D-Modell (bei uns entfallen)", False
        elif self.arc is None:
            self.ergebnis, self.synchron = "fehlt im S&D-Modell (neu bei uns)", False
        else:
            self.synchron = self.geometrie_ok and not neu
            teile = list(self.teile) + (["neu von ARC: " + " + ".join(neu)] if neu else [])
            self.ergebnis = "✓ synchron" if self.synchron else " · ".join(teile)
        return self


def _natuerlich(text):
    """Sortierschlüssel: „9“ vor „10“, „A2“ vor „A10“."""
    return [(0, int(s), "") if s.isdigit() else (1, 0, s.lower()) for s in re.split(r"(\d+)", text or "") if s]


def abgleichen(doc, ld, unsere, toleranz_mm=10, fang_mm=50):
    """Zeilen für alle unsere S&D (``unsere``) und alle Durchbrüche des S&D-Modells ``ld`` (geöffnet oder verknüpft).

    Verglichen wird in internen Koordinaten – das S&D-Modell hat dieselben wie unser Modell."""
    arc = [e for e in DB.FilteredElementCollector(ld).OfCategory(GM).OfClass(DB.FamilyInstance)]
    nach_id = dict((_text(e, ID_GUID), e) for e in arc if _text(e, ID_GUID))
    zeilen, benutzt, ohne = [], set(), []
    for u in unsere:
        a = nach_id.get(u.UniqueId)
        if a is None:
            ohne.append(u)
            continue
        benutzt.add(eid(a.Id))
        zeilen.append(Zeile(u, a, toleranz_mm))
    # Ohne passende DBK_ID: über die Lage zuordnen (z. B. von der Architektur neu gesetzt)
    rest_mitte = [(a, _mitte_groesse(a)[0]) for a in arc if eid(a.Id) not in benutzt]
    for u in ohne:
        m, _ = _mitte_groesse(u)
        treffer = None
        if m:
            for a, ma in rest_mitte:
                if ma and eid(a.Id) not in benutzt and max(abs(x - y) for x, y in zip(m, ma)) <= fang_mm:
                    treffer = a
                    break
        if treffer is not None:
            benutzt.add(eid(treffer.Id))
        zeilen.append(Zeile(u, treffer, toleranz_mm))
    for a in arc:
        if eid(a.Id) not in benutzt:
            zeilen.append(Zeile(None, a, toleranz_mm))
    zeilen.sort(key=lambda z: (z.synchron, _natuerlich(z.nummer)))
    return zeilen


def _zu_uebernehmen(z, mit_freigabe=True, mit_kommentar=True, nur_geometrie_ok=False):
    """Was müsste an unserem Durchbruch geändert werden? {GUID: Wert} – leer = nichts."""
    if z.unser is None or z.arc is None or (nur_geometrie_ok and not z.geometrie_ok):
        return {}
    werte = {}
    if mit_freigabe and z.freigabe_arc is not None and z.freigabe_arc != z.freigabe_uns:
        werte[FREIGABE_GUID] = bool(z.freigabe_arc)
    if mit_kommentar and z.kommentar_arc and z.kommentar_arc != z.kommentar_uns:
        werte[KOMMENTAR_GUID] = z.kommentar_arc
    return werte


def uebernehmen(doc, zeilen, mit_freigabe=True, mit_kommentar=True, nur_geometrie_ok=False):
    """Freigabe/Kommentar der Architektur an unsere Durchbrüche schreiben – nur wo sich etwas ändert; nur diese
    werden ausgecheckt (Kollegen bleiben ungestört). Gibt (geändert, ohne Änderung, gesperrt)."""
    plan = [(z, _zu_uebernehmen(z, mit_freigabe, mit_kommentar, nur_geometrie_ok)) for z in zeilen]
    aendern = [(z, w) for z, w in plan if w]
    ohne = sum(1 for z, w in plan if not w and z.unser is not None and z.arc is not None)
    if not aendern:
        return 0, ohne, 0
    frei = set(eid(z.unser.Id) for z, _ in aendern)
    if doc.IsWorkshared:                        # auschecken ohne offene Transaktion
        frei = set(eid(i) for i in DB.WorksharingUtils.CheckoutElements(
            doc, List[DB.ElementId]([z.unser.Id for z, _ in aendern])))
    geaendert = gesperrt = 0
    with _transaktion(doc, "DBK: Prüfung der Architektur übernehmen") as t:
        t.Start()
        rueckfluss.parameter_sicherstellen(doc, [doc.Settings.Categories.get_Item(GM)], PARAM_UNS)
        for z, werte in aendern:
            if eid(z.unser.Id) not in frei:
                gesperrt += 1
                continue
            for g, w in werte.items():
                _setzen(z.unser, g, w)
            geaendert += 1
        t.Commit()
    for z in zeilen:
        z.aktualisieren()
    return geaendert, ohne, gesperrt


FILTER = [
    ("Handlungsbedarf (nicht synchron)", lambda z: not z.synchron),
    ("Neu von der Architektur (Freigabe, Kommentar)", lambda z: bool(z.neu_von_arc)),
    ("Lage, Größe oder Typ weicht ab / fehlt", lambda z: not z.geometrie_ok),
    ("Freigegeben (Architektur)", lambda z: z.freigabe_arc is True),
    ("Nicht freigegeben (Architektur)", lambda z: z.freigabe_arc is False),
    ("Noch nicht geprüft", lambda z: z.arc is not None and z.freigabe_arc is None),
    ("Synchron", lambda z: z.synchron),
    ("Alle", lambda z: True),
]


# ------------------------------------------------------------------ 3. Zurückspielen (ins geöffnete S&D-Modell)

def _besitzer(d, i):
    try:
        return DB.WorksharingUtils.GetWorksharingTooltipInfo(d, i).Owner or "?"
    except Exception:
        return "?"


def _bearbeitbar(d, ids):
    """Elemente im (geteilten) S&D-Modell auschecken – ohne offene Transaktion aufrufen.
    Gibt (frei als Menge der IDs, {ID: Besitzer} der gesperrten)."""
    if not ids:
        return set(), {}
    if not d.IsWorkshared:
        return set(eid(i) for i in ids), {}
    frei = set(eid(i) for i in DB.WorksharingUtils.CheckoutElements(d, List[DB.ElementId](ids)))
    return frei, dict((eid(i), _besitzer(d, i)) for i in ids if eid(i) not in frei)


def _setzen(e, guid, wert):
    p = e.get_Parameter(guid)
    if p is None or p.IsReadOnly:
        return False
    if isinstance(wert, bool):
        p.Set(1 if wert else 0)
    else:
        p.Set(wert or "")
    return True


def _kopieren(doc, quellen, ziel):
    """Unsere Durchbrüche ins S&D-Modell kopieren (gleiche Lage), Ebenen nach Namen zuordnen.
    In einer Transaktion auf ``ziel`` aufrufen. Gibt {UniqueId des Originals: Kopie}."""
    if not quellen:
        return {}
    ebenen = dict((l.Name, l) for l in DB.FilteredElementCollector(ziel).OfClass(DB.Level))
    fehlend = {}
    for e in quellen:                          # Ebenen, die das S&D-Modell noch nicht hat, mitbringen
        for i in ebenen_von(e):
            l = doc.GetElement(i)
            if l.Name not in ebenen:
                fehlend[l.Name] = l.Id
    opt = DB.CopyPasteOptions()
    opt.SetDuplicateTypeNamesHandler(_Typen())
    if fehlend:
        DB.ElementTransformUtils.CopyElements(doc, List[DB.ElementId](list(fehlend.values())), ziel,
                                              DB.Transform.Identity, opt)
        ebenen = dict((l.Name, l) for l in DB.FilteredElementCollector(ziel).OfClass(DB.Level))
    kopiert = DB.ElementTransformUtils.CopyElements(doc, List[DB.ElementId]([e.Id for e in quellen]), ziel,
                                                    DB.Transform.Identity, opt)
    original = {}
    for e in quellen:
        original.setdefault(_schluessel(e), []).append(e)
    ergebnis = {}
    for i in kopiert:
        k = ziel.GetElement(i)
        if not isinstance(k, DB.FamilyInstance):
            continue
        liste = original.get(_schluessel(k)) or []
        if not liste:
            continue
        o = liste.pop(0)
        # Ebenen-Parameter auf die gleichnamigen Ebenen des S&D-Modells setzen, Lage danach prüfen
        for p in o.Parameters:
            if p.StorageType != DB.StorageType.ElementId or not p.HasValue:
                continue
            l = doc.GetElement(p.AsElementId())
            if not isinstance(l, DB.Level) or l.Name not in ebenen:
                continue
            d = p.Definition
            eingebaut = isinstance(d, DB.InternalDefinition) and d.BuiltInParameter != DB.BuiltInParameter.INVALID
            pk = k.get_Parameter(d.BuiltInParameter) if eingebaut else k.LookupParameter(d.Name)
            if pk is not None and not pk.IsReadOnly and pk.AsElementId() != ebenen[l.Name].Id:
                try:
                    pk.Set(ebenen[l.Name].Id)
                except Exception:
                    pass
        if isinstance(o.Location, DB.LocationPoint) and isinstance(k.Location, DB.LocationPoint):
            ziel.Regenerate()
            versatz = o.Location.Point - k.Location.Point
            if versatz.GetLength() > 1e-6:
                DB.ElementTransformUtils.MoveElement(ziel, k.Id, versatz)
        ergebnis[o.UniqueId] = k
    return ergebnis


def _nachziehen(z):
    """Unveränderter Durchbruch: nur, was im S&D-Modell wirklich fehlt (sonst bleibt er unangetastet). {GUID: Wert}

    - Freigabe/Kommentar aus der ersten Fassung (Text in DBK_Status/DBK_Kommentar) in die neuen Parameter
    - Hinweis „Neu“/„Geändert …“ auf „unverändert“, sobald die Architektur ihn geprüft hat"""
    a = z.arc
    werte = {}
    p = a.get_Parameter(FREIGABE_GUID)
    if z.freigabe_arc is not None and (p is None or not p.HasValue):
        werte[FREIGABE_GUID] = bool(z.freigabe_arc)
    if z.kommentar_arc and a.get_Parameter(KOMMENTAR_GUID) is None:
        werte[KOMMENTAR_GUID] = z.kommentar_arc
    aend = _text(a, AENDERUNG_GUID)
    if aend and aend != "unverändert" and not aend.startswith("Entfällt") and z.freigabe_arc is not None:
        werte[AENDERUNG_GUID] = "unverändert"
    return werte


def planen(doc, ziel, ansicht, toleranz_mm=10):
    """Was würde „Zurückspielen“ tun? Ändert nichts. Gibt ein dict mit Zeilen und Listen."""
    zeilen = abgleichen(doc, ziel, sd_in_ansicht(doc, ansicht), toleranz_mm)
    unv = [z for z in zeilen if z.unser is not None and z.arc is not None and z.geometrie_ok]
    plan = {
        "ziel": ziel, "ansicht": ansicht, "zeilen": zeilen,
        "uebernehmen": [z for z in zeilen if _zu_uebernehmen(z)],
        "geaendert": [z for z in zeilen if z.unser is not None and z.arc is not None and not z.geometrie_ok],
        "neu": [z for z in zeilen if z.unser is not None and z.arc is None],
        "weg": [z for z in zeilen if z.unser is None],
        "nachziehen": [(z, _nachziehen(z)) for z in unv if _nachziehen(z)],
        "unveraendert": len(unv),
    }
    plan["gruppe"] = rueckfluss.gruppe_falsch(doc) + rueckfluss.gruppe_falsch(ziel)    # Parameter nach „Abhängigkeiten“
    plan["sd_aenderungen"] = len(plan["geaendert"]) + len(plan["neu"]) + len(plan["weg"]) + len(plan["nachziehen"])
    plan["nichts"] = not plan["sd_aenderungen"] and not plan["uebernehmen"] and not plan["gruppe"]
    return plan


def plan_text(plan):
    def nr(liste):
        n = [z.nummer for z in liste][:12]
        return (" (" + ", ".join(n) + (" …" if len(liste) > 12 else "") + ")") if n else ""
    return ("In unser Modell übernehmen (Freigabe/Kommentar der Architektur): %d%s\n\n"
            "Im S&D-Modell „%s“:\n"
            "  %d geändert – werden ersetzt, „bitte erneut prüfen“%s\n"
            "  %d neu – werden hinzugefügt%s\n"
            "  %d fehlen bei uns – „Entfällt“ (bzw. gelöscht, wenn schon „Entfällt“)%s\n"
            "  %d Werte nachtragen (Freigabe aus der ersten Fassung, geprüfte Hinweise zurücksetzen)\n"
            "  %d bleiben unangetastet%s"
            % (len(plan["uebernehmen"]), nr(plan["uebernehmen"]), plan["ziel"].Title,
               len(plan["geaendert"]), nr(plan["geaendert"]), len(plan["neu"]), nr(plan["neu"]),
               len(plan["weg"]), nr(plan["weg"]), len(plan["nachziehen"]),
               plan["unveraendert"] - len(plan["nachziehen"]),
               ("\n\n%d DBK-Parameter werden in die Gruppe „Abhängigkeiten“ verschoben." % plan["gruppe"])
               if plan["gruppe"] else ""))


def ausfuehren(doc, plan, sicherung_basis, melden=lambda t: None):
    """Plan umsetzen: erst Sicherung des S&D-Modells (Excel, JSON, PDF), dann übernehmen, dann nur die Änderungen
    im S&D-Modell. Speichern bzw. Synchronisieren macht der Benutzer selbst – so entsteht in ACC die nächste Version."""
    from . import sicherung
    ziel = plan["ziel"]
    if ziel.IsReadOnly:
        raise ValueError("„%s“ ist schreibgeschützt geöffnet." % ziel.Title)
    melden("Sicherung des S&D-Modells (Excel, JSON, PDF) …")
    ordner, n, pdf_fehler = sicherung.sichern(ziel, sicherung_basis)
    erg = {"sicherung": ordner, "gesichert": n, "pdf_fehler": pdf_fehler, "unveraendert": plan["unveraendert"],
           "geaendert": 0, "neu": 0, "entfaellt": 0, "geloescht": 0, "nachgezogen": 0, "gesperrt": {}}
    melden("Prüfung der Architektur in unser Modell übernehmen …")
    erg["uebernommen"], _, erg["gesperrt_uns"] = uebernehmen(doc, plan["zeilen"], True, True, False)
    for d in (doc, ziel):                       # DBK-Parameter in „Abhängigkeiten“
        if rueckfluss.gruppe_falsch(d):
            with _transaktion(d, "DBK: Parameter nach Abhängigkeiten") as t:
                t.Start()
                rueckfluss.gruppe_angleichen(d)
                t.Commit()
    if not plan["sd_aenderungen"]:
        return erg
    betroffen = ([z.arc.Id for z in plan["geaendert"] + plan["weg"]] + [z.arc.Id for z, _ in plan["nachziehen"]])
    melden("S&D-Modell: betroffene Elemente auschecken …")
    frei, gesperrt = _bearbeitbar(ziel, betroffen)
    erg["gesperrt"] = dict((z.nummer, gesperrt[eid(z.arc.Id)])
                           for z in plan["geaendert"] + plan["weg"] + [z for z, _ in plan["nachziehen"]]
                           if eid(z.arc.Id) in gesperrt)
    melden("S&D-Modell aktualisieren …")
    with _transaktion(ziel, "DBK: S&D zurückspielen") as t:
        t.Start()
        rueckfluss.parameter_sicherstellen(ziel, [ziel.Settings.Categories.get_Item(GM)], PARAM_EXPORT)
        for z, werte in plan["nachziehen"]:
            if eid(z.arc.Id) in frei:
                for g, w in werte.items():
                    _setzen(z.arc, g, w)
                erg["nachgezogen"] += 1
        ersetzen = [z for z in plan["geaendert"] if eid(z.arc.Id) in frei]
        kopien = _kopieren(doc, [z.unser for z in ersetzen + plan["neu"]], ziel)
        for z in ersetzen:
            k = kopien.get(z.unser.UniqueId)
            if k is None:
                continue
            _setzen(k, ID_GUID, z.unser.UniqueId)
            _setzen(k, KOMMENTAR_GUID, z.kommentar_arc)
            _setzen(k, AENDERUNG_GUID, z.aenderung + " – bitte erneut prüfen")
            ziel.Delete(z.arc.Id)
            erg["geaendert"] += 1
        for z in plan["neu"]:
            k = kopien.get(z.unser.UniqueId)
            if k is not None:
                _setzen(k, ID_GUID, z.unser.UniqueId)
                _setzen(k, AENDERUNG_GUID, "Neu")
                erg["neu"] += 1
        for z in plan["weg"]:
            if eid(z.arc.Id) not in frei:
                continue
            if _text(z.arc, AENDERUNG_GUID).startswith("Entfällt"):
                ziel.Delete(z.arc.Id)             # war schon eine Runde „Entfällt“
                erg["geloescht"] += 1
            else:
                _setzen(z.arc, AENDERUNG_GUID, "Entfällt")
                erg["entfaellt"] += 1
        t.Commit()
    _merker(doc, {"ansicht": plan["ansicht"].Name, "sd_modell": ziel.Title, "zeit": time.strftime("%d.%m.%Y %H:%M")})
    return erg
