# -*- coding: utf-8 -*-
"""Closed BIM in Revit: S&D-Modell für die Architektur exportieren, ihre Prüfung zurückholen, Änderungen zurückspielen.

Jedes Fachmodell (HLS, ELT, …) hat sein eigenes S&D-Modell; alle nutzen dasselbe Werkzeug.

  1. **Neues S&D-Modell** (einmalig) – alles Sichtbare einer 3D-Ansicht samt Ebenen in ein eigenes Revit-Projekt
     kopieren: Durchbrüche (Allgemeines Modell) und weitere Elemente (z. B. Leerrohre). Gleiche interne und gemeinsame
     Koordinaten, je Ebene ein Grundriss, eine 3D-Ansicht, eine Bauteilliste „S&D Liste“. Parameter: ``DBK_ID``
     (UniqueId unseres Originals, an allen Elementen), ``DBK_Aenderung`` (Neu / Geändert … / Entfällt – leer, wenn
     nichts zu tun ist, an allen), ``DBK_ARC_Freigabe`` (Ja/Nein, leer = ungeprüft) und ``DBK_ARC_Kommentar`` (nur
     Durchbrüche).
  2. **Unstimmigkeiten** – ein S&D-Modell (verknüpft oder geöffnet) mit unseren Durchbrüchen vergleichen: Zuordnung über
     ``DBK_ID`` (sonst Lage), Lage, Größe, Typ, Prüfwerte; Freigabe und Kommentar zu uns übernehmen; Bericht als PDF.
  3. **S&D aktualisieren** – ins geöffnete S&D-Modell nur die Abweichungen eintragen (Durchbrüche und weitere Elemente
     einzeln), vorher sichern. Synchronisieren = nächste Version in ACC.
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


def _durchbrueche(sammler):
    """Durchbrüche = Exemplare der Kategorie Allgemeines Modell, ohne verschachtelte Teilfamilien."""
    return [e for e in sammler.OfCategory(GM).OfClass(DB.FamilyInstance) if e.SuperComponent is None]


def sd_in_ansicht(doc, ansicht):
    """Sichtbare Durchbrüche der Ansicht (ohne Verknüpfungen)."""
    return _durchbrueche(DB.FilteredElementCollector(doc, ansicht.Id))


# Was außer den Durchbrüchen mitgeht: alle sichtbaren Bauteile (z. B. Leerrohre), aber keine Systeme, Verknüpfungen,
# Ansichten, Ebenen, Linien, Gruppen, Dämmungen (kommen mit ihrem Rohr) und keine verschachtelten Teile.
_OHNE_KLASSEN = (DB.RevitLinkInstance, DB.ImportInstance, DB.MEPSystem, DB.AssemblyInstance, DB.InsulationLiningBase,
                 DB.Level, DB.Grid, DB.View, DB.SpatialElement, DB.CurveElement, DB.Group, DB.ElementType,
                 DB.SketchPlane, DB.ReferencePlane)


def _ist_durchbruch(e):
    return (isinstance(e, DB.FamilyInstance) and e.SuperComponent is None and e.Category is not None
            and e.Category.BuiltInCategory == GM)


def _bauteil(e):
    c = e.Category
    if c is None or c.CategoryType != DB.CategoryType.Model:
        return False
    if e.GetType().Name == "Element":           # Achsen, Kameras u. Ä. – keine eigenständigen Bauteile
        return False
    if isinstance(e, _OHNE_KLASSEN):
        return False
    return not (isinstance(e, DB.FamilyInstance) and e.SuperComponent is not None)


def weitere_in_ansicht(doc, ansicht):
    """Alles andere Sichtbare der Ansicht, das mit ins S&D-Modell geht (z. B. Leerrohre, Dosen)."""
    return [e for e in DB.FilteredElementCollector(doc, ansicht.Id).WhereElementIsNotElementType()
            if _bauteil(e) and not _ist_durchbruch(e)]


def _weitere_im_sd(d):
    """Weitere Elemente des S&D-Modells mit Kennung (von uns kopiert) – {DBK_ID: Element}."""
    erg = {}
    for e in DB.FilteredElementCollector(d).WhereElementIsNotElementType():
        if _bauteil(e) and not _ist_durchbruch(e):
            i = _text(e, ID_GUID)
            if i:
                erg[i] = e
    return erg


def _typname(e):
    t = e.Document.GetElement(e.GetTypeId())
    if t is None:
        return ""
    try:
        name = DB.Element.Name.__get__(t)       # t.Name ist bei Typen in IronPython mehrdeutig
    except Exception:
        p = t.get_Parameter(DB.BuiltInParameter.ALL_MODEL_TYPE_NAME)
        name = p.AsString() if p else ""
    return "%s : %s" % (getattr(t, "FamilyName", "") or "", name)


def _schluessel(e):
    """Typ + Lage – findet nach dem Kopieren zu jedem Original seine Kopie (gleiche interne Koordinaten)."""
    if isinstance(e, DB.FamilyInstance) and isinstance(e.Location, DB.LocationPoint):
        p = e.Location.Point
        return (e.Symbol.FamilyName, e.Name, int(round(p.X * FUSS_MM)), int(round(p.Y * FUSS_MM)),
                int(round(p.Z * FUSS_MM)))
    bb = e.get_BoundingBox(None)
    punkte = (bb.Min, bb.Max) if bb is not None else ()
    return (_typname(e), "") + tuple(int(round(c * FUSS_MM)) for p in punkte for c in (p.X, p.Y, p.Z))


def _zuordnen(originale, kopien, toleranz_mm=2):
    """[(Original, Kopie)] – gleicher Typ, gleiche Lage (Kopie mit Transform.Identity). Deckungsgleiche der Reihe nach;
    was durch Rundung knapp danebenliegt, über eine kleine Toleranz."""
    offen = {}
    for o in originale:
        offen.setdefault(_schluessel(o), []).append(o)
    paare, rest = [], []
    for k in kopien:
        liste = offen.get(_schluessel(k))
        if liste:
            paare.append((liste.pop(0), k))
        else:
            rest.append(k)
    if rest:
        uebrig = [(s, o) for s, liste in offen.items() for o in liste]
        for k in rest:
            sk = _schluessel(k)
            for j, (so, o) in enumerate(uebrig):
                if (len(so) == len(sk) and so[:2] == sk[:2]
                        and all(abs(a - b) <= toleranz_mm for a, b in zip(so[2:], sk[2:]))):
                    paare.append((o, k))
                    del uebrig[j]
                    break
    return paare


def _ids_kopieren(doc, ids, ziel, opt):
    """CopyElements; klappt es nicht in einem Rutsch (z. B. Wirt fehlt), einzeln. Gibt (neue IDs, nicht kopierte)."""
    if not ids:
        return [], []
    try:
        return list(DB.ElementTransformUtils.CopyElements(doc, List[DB.ElementId](ids), ziel,
                                                          DB.Transform.Identity, opt)), []
    except Exception:
        if len(ids) == 1:
            return [], list(ids)
    neu, fehl = [], []
    for i in ids:
        n, f = _ids_kopieren(doc, [i], ziel, opt)
        neu += n
        fehl += f
    return neu, fehl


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


def freigabe(e, alt_lesen=True):
    """True = freigegeben, False = nicht freigegeben, None = noch nicht geprüft (Ja/Nein leer).

    alt_lesen: fehlt DBK_ARC_Freigabe, den Text aus der ersten Fassung (DBK_Status) lesen – nur im S&D-Modell;
    in unserem Modell zählt allein DBK_ARC_Freigabe (sonst gilt dort „schon übernommen“, obwohl der Parameter fehlt)."""
    if e is None:
        return None
    p = e.get_Parameter(FREIGABE_GUID)
    if p is not None and p.HasValue:
        return p.AsInteger() == 1
    alt = _text(e, ALT_STATUS_GUID).lower() if alt_lesen else ""   # Übergang: erste Fassung, bis entfernt
    if not alt:
        return None
    return "frei" in alt and "nicht" not in alt


def kommentar(e, alt_lesen=True):
    if e is None:
        return ""
    return _text(e, KOMMENTAR_GUID) or (_text(e, ALT_KOMMENTAR_GUID) if alt_lesen else "")


ALTE_PARAMETER = set(p[0] for p in rueckfluss.PARAMETER)    # im S&D-Modell überflüssig (Viewer bzw. erste Fassung)


def alte_parameter(d):
    """Welche alten DBK-Parameter (DBK_Status, DBK_Kommentar …) sind im S&D-Modell noch angelegt?"""
    return sorted(n for n in rueckfluss._gebunden(d) if n in ALTE_PARAMETER)


def alte_parameter_entfernen(d):
    """Alte DBK-Parameter aus dem S&D-Modell entfernen – erst nachdem ihre Werte übernommen sind. In einer Transaktion."""
    weg = []
    it = d.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        if it.Key.Name in ALTE_PARAMETER:
            weg.append(it.Key)
    for defi in weg:
        d.ParameterBindings.Remove(defi)
    return [x.Name for x in weg]


def parameter_fehlen(doc):
    """Welche Parameter für die Prüfung der Architektur fehlen in unserem Modell? (Namen)"""
    vorhanden = rueckfluss._gebunden(doc)
    return [p[0] for p in PARAM_UNS if p[0] not in vorhanden]


def parameter_anlegen(doc):
    """DBK_ARC_Freigabe und DBK_ARC_Kommentar in unserem Modell anlegen (Gruppe „Abhängigkeiten“). Gibt die Anzahl."""
    if not parameter_fehlen(doc):
        return 0
    with _transaktion(doc, "DBK: Parameter für die Prüfung der Architektur") as t:
        t.Start()
        n = rueckfluss.parameter_sicherstellen(doc, [doc.Settings.Categories.get_Item(GM)], PARAM_UNS)
        t.Commit()
    return n


def ja_nein(w):
    return "" if w is None else ("Ja" if w else "Nein")


# ------------------------------------------------------------------ Welches S&D-Modell?

def _sd_ids(d):
    ids = [_text(e, ID_GUID) for e in _durchbrueche(DB.FilteredElementCollector(d))]
    return [i for i in ids if i]


def sd_quellen(doc, unsere=None, nur_geoeffnet=False):
    """Alle geöffneten Modelle und geladenen Verknüpfungen – zum Auswählen, welches geprüft wird.

    [(Bezeichnung, Dokument, geöffnet?, Durchbrüche mit DBK_ID, davon aus diesem Modell)]. Oben stehen die S&D-Modelle,
    die zu unseren Durchbrüchen passen; Modelle ohne DBK_ID (z. B. das Architekturmodell) kommen danach. Ein
    geöffnetes Modell ist in Revit als Verknüpfung ausgeladen – deshalb beides."""
    uids = set(e.UniqueId for e in (unsere or []))
    ergebnis, gesehen = [], set()
    for d in doc.Application.Documents:
        if d.IsLinked or d.IsFamilyDocument or d.Equals(doc):
            continue
        ids = _sd_ids(d)
        gesehen.add(d.Title)
        ergebnis.append(("%s  (geöffnet)" % d.Title, d, True, len(ids), sum(1 for i in ids if i in uids)))
    if not nur_geoeffnet:
        for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
            ld = li.GetLinkDocument()
            if ld is None or ld.Title in gesehen:
                continue
            ids = _sd_ids(ld)
            gesehen.add(ld.Title)
            ergebnis.append(("%s  (Verknüpfung)" % ld.Title, ld, False, len(ids), sum(1 for i in ids if i in uids)))
    ergebnis.sort(key=lambda x: (-x[4], -x[3], not x[2], x[0].lower()))
    return ergebnis


def quelle_text(q):
    """Kurzer Eintrag für die Auswahlliste."""
    b, _, _, n, t = q
    if not n:
        return "%s  ·  kein S&D-Modell" % b
    return "%s  ·  %d Durchbrüche, %d von uns" % (b, n, t)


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


SCHRITTE_NEU = ["Neues Projekt anlegen", "Durchbrüche, weitere Elemente und Ebenen kopieren", "Kennung, Ansichten, Bauteilliste",
                "Speichern"]


def exportieren(doc, ansicht, pfad, melden=lambda i: None, werte=None):
    """Durchbrüche der 3D-Ansicht in ein neues Revit-Projekt kopieren und unter ``pfad`` speichern.
    melden(i): Schritt i aus SCHRITTE_NEU beginnt.

    werte: {UniqueId unseres Durchbruchs: {"freigabe": True/False/None, "kommentar", "aenderung"}} – beim Zurückspielen.
    Ist ``pfad`` schon vorhanden (z. B. verknüpft), wird die Datei ersetzt – im ACC-Ordner = nächste Version."""
    app = doc.Application
    quellen = sd_in_ansicht(doc, ansicht)
    weitere = weitere_in_ansicht(doc, ansicht)
    if not quellen:
        raise ValueError("In der Ansicht „%s“ ist kein Durchbruch (Allgemeines Modell) sichtbar." % ansicht.Name)
    ebenen = {}
    for e in quellen + weitere:
        for i in ebenen_von(e):
            ebenen[eid(i)] = i
    melden(0)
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
            _weitere_binden(neu, doc, weitere)
            # Gemeinsame Koordinaten wie im Fachmodell – Verknüpfen „Gemeinsame Koordinaten“ passt dann auch
            neu.ActiveProjectLocation.SetProjectPosition(DB.XYZ.Zero, doc.ActiveProjectLocation.GetProjectPosition(DB.XYZ.Zero))
            t.Commit()
        melden(1)
        opt = DB.CopyPasteOptions()
        opt.SetDuplicateTypeNamesHandler(_Typen())
        with _transaktion(neu, "DBK: S&D kopieren") as t:
            t.Start()
            kopiert, fehl = _ids_kopieren(doc, list(ebenen.values()) + [e.Id for e in quellen + weitere], neu, opt)
            t.Commit()
        kopien = [neu.GetElement(i) for i in kopiert]
        neue_ebenen = [k for k in kopien if isinstance(k, DB.Level)]
        melden(2)
        with _transaktion(neu, "DBK: Kennung, Ansichten") as t:
            t.Start()
            for o, k in _zuordnen(weitere, [k for k in kopien if k is not None and not _ist_durchbruch(k)]):
                _setzen(k, ID_GUID, o.UniqueId)
            zugeordnet = 0
            for o, k in _zuordnen(quellen, [k for k in kopien if k is not None and _ist_durchbruch(k)]):
                uid = o.UniqueId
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
        melden(3)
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
    melden(len(SCHRITTE_NEU))
    return {"anzahl": len(quellen), "zugeordnet": zugeordnet, "ebenen": len(neue_ebenen), "pfad": pfad,
            "weitere": len(weitere), "nicht_kopiert": len(fehl)}


def _weitere_binden(ziel, quelle, weitere):
    """DBK_ID und DBK_Aenderung auch an die Kategorien der weiteren Elemente binden (Leerrohre …). In einer Transaktion."""
    if not weitere:
        return
    kat = {}
    for e in weitere:
        try:
            c = ziel.Settings.Categories.get_Item(e.Category.BuiltInCategory)
        except Exception:
            c = None                            # eigene Kategorie ohne Gegenstück – ohne Kennung kopiert
        if c is not None:
            kat[eid(c.Id)] = c
    kat[eid(ziel.Settings.Categories.get_Item(GM).Id)] = ziel.Settings.Categories.get_Item(GM)
    rueckfluss.parameter_sicherstellen(ziel, kat.values(), [rueckfluss.PARAMETER_ID, rueckfluss.PARAMETER_SD[2]])


# ------------------------------------------------------------------ 2. Abgleich

def _mitte_groesse(e):
    bb = e.get_BoundingBox(None)
    if bb is None:
        return None, None
    lo, hi = bb.Min, bb.Max
    mitte = [(a + b) / 2.0 * FUSS_MM for a, b in ((lo.X, hi.X), (lo.Y, hi.Y), (lo.Z, hi.Z))]
    groesse = [(b - a) * FUSS_MM for a, b in ((lo.X, hi.X), (lo.Y, hi.Y), (lo.Z, hi.Z))]
    return mitte, groesse


def _vergleich(unser, arc, toleranz_mm):
    """Lage, Größe (Umgrenzung) und Typ vergleichen. Gibt (Abweichungen, Δ Lage, Δ Größe) – Texte in mm."""
    m1, g1 = _mitte_groesse(unser)
    m2, g2 = _mitte_groesse(arc)
    dl = max(abs(a - b) for a, b in zip(m1, m2)) if m1 and m2 else None
    dg = max(abs(a - b) for a, b in zip(g1, g2)) if g1 and g2 else None
    d_lage = "%d" % round(dl) if dl is not None else "?"
    d_groesse = "%d" % round(dg) if dg is not None else "?"
    teile = []
    if dl is None or dl > toleranz_mm:
        teile.append("Lage %s mm" % d_lage)
    if dg is None or dg > toleranz_mm:
        teile.append("Größe %s mm" % d_groesse)
    if _typname(unser) != _typname(arc):
        teile.append("Typ")
    return teile, d_lage, d_groesse


class Weiteres(object):
    """Ein weiteres Element (z. B. Leerrohr) im Abgleich – nur Lage, Größe, Typ; keine Prüfung durch die Architektur."""

    def __init__(self, unser, arc, toleranz_mm=10):
        self.unser, self.arc = unser, arc
        e = unser if unser is not None else arc
        self.kategorie = e.Category.Name if e.Category is not None else "?"
        self.nummer = "%s %s" % (self.kategorie, eid(e.Id))
        self.teile = []
        if unser is not None and arc is not None:
            self.teile = _vergleich(unser, arc, toleranz_mm)[0]
        self.geometrie_ok = unser is not None and arc is not None and not self.teile
        self.aenderung = "Geändert: " + ", ".join(self.teile) if self.teile else ""


def weitere_abgleichen(ziel, weitere, toleranz_mm=10):
    """Weitere Elemente unserer Ansicht gegen die mit Kennung im S&D-Modell. Elemente ohne Kennung bleiben unberührt."""
    im_sd = _weitere_im_sd(ziel)
    zeilen = []
    for u in weitere:
        zeilen.append(Weiteres(u, im_sd.pop(u.UniqueId, None), toleranz_mm))
    for a in im_sd.values():
        zeilen.append(Weiteres(None, a, toleranz_mm))
    return zeilen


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
            teile, self.d_lage, self.d_groesse = _vergleich(unser, arc, toleranz_mm)
            self.geometrie_ok = not teile
            self.aenderung = "unverändert" if self.geometrie_ok else "Geändert: " + ", ".join(teile)
        self.teile = teile
        self.aktualisieren()

    def aktualisieren(self):
        """Prüfwerte bei uns neu lesen und das Ergebnis bilden."""
        self.freigabe_uns, self.kommentar_uns = freigabe(self.unser, False), kommentar(self.unser, False)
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
    arc = _durchbrueche(DB.FilteredElementCollector(ld))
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
    parameter_anlegen(doc)                      # Parameter immer anlegen – auch wenn gerade nichts zu übernehmen ist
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
    """Unsere Elemente (Durchbrüche und weitere) ins S&D-Modell kopieren (gleiche Lage), Ebenen nach Namen zuordnen.
    In einer Transaktion auf ``ziel`` aufrufen. Gibt ({UniqueId des Originals: Kopie}, Anzahl nicht kopierbarer)."""
    if not quellen:
        return {}, 0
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
        _ids_kopieren(doc, list(fehlend.values()), ziel, opt)
        ebenen = dict((l.Name, l) for l in DB.FilteredElementCollector(ziel).OfClass(DB.Level))
    kopiert, fehl = _ids_kopieren(doc, [e.Id for e in quellen], ziel, opt)
    kopien = [ziel.GetElement(i) for i in kopiert]
    paare = (_zuordnen([e for e in quellen if _ist_durchbruch(e)], [k for k in kopien if k and _ist_durchbruch(k)]) +
             _zuordnen([e for e in quellen if not _ist_durchbruch(e)],
                       [k for k in kopien if k and _bauteil(k) and not _ist_durchbruch(k)]))
    ergebnis = {}
    for o, k in paare:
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
        ergebnis[o.UniqueId] = k
    ziel.Regenerate()                           # einmal für alle – dann Versatz durch den Ebenenwechsel ausgleichen
    for o, k in paare:
        if isinstance(o.Location, DB.LocationPoint) and isinstance(k.Location, DB.LocationPoint):
            versatz = o.Location.Point - k.Location.Point
        else:
            b1, b2 = o.get_BoundingBox(None), k.get_BoundingBox(None)
            versatz = (b1.Min - b2.Min) if b1 is not None and b2 is not None else DB.XYZ.Zero
        if versatz.GetLength() > 1e-6:
            try:
                DB.ElementTransformUtils.MoveElement(ziel, k.Id, versatz)
            except Exception:
                pass
    return ergebnis, len(fehl)


def _nachziehen(z):
    """Unveränderter Durchbruch: nur, was im S&D-Modell wirklich fehlt (sonst bleibt er unangetastet). {GUID: Wert}

    - Freigabe/Kommentar aus der ersten Fassung (Text in DBK_Status/DBK_Kommentar) in die neuen Parameter
    - Hinweis „Neu“/„Geändert …“ leeren, sobald die Architektur ihn geprüft hat"""
    a = z.arc
    werte = {}
    p = a.get_Parameter(FREIGABE_GUID)
    if z.freigabe_arc is not None and (p is None or not p.HasValue):
        werte[FREIGABE_GUID] = bool(z.freigabe_arc)          # aus der ersten Fassung übernehmen
    if z.kommentar_arc and not _text(a, KOMMENTAR_GUID):
        werte[KOMMENTAR_GUID] = z.kommentar_arc
    aend = _text(a, AENDERUNG_GUID)
    # DBK_Aenderung nur, solange es etwas zu tun gibt: geprüft (oder alter Wert „unverändert“) → leeren
    if aend and not aend.startswith("Entfällt") and (z.freigabe_arc is not None or aend == "unverändert"):
        werte[AENDERUNG_GUID] = ""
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
    # Weitere Elemente (Leerrohre …): einzeln abgleichen; Hinweis „Neu/Geändert“ gilt eine Runde, dann wird er geleert
    wz = weitere_abgleichen(ziel, weitere_in_ansicht(doc, ansicht), toleranz_mm)
    plan["w_geaendert"] = [z for z in wz if z.unser is not None and z.arc is not None and not z.geometrie_ok]
    plan["w_neu"] = [z for z in wz if z.arc is None]
    plan["w_weg"] = [z for z in wz if z.unser is None]
    w_unv = [z for z in wz if z.geometrie_ok]
    plan["w_nachziehen"] = [z for z in w_unv if _text(z.arc, AENDERUNG_GUID)
                            and not _text(z.arc, AENDERUNG_GUID).startswith("Entfällt")]
    plan["w_unveraendert"] = len(w_unv)
    plan["gruppe"] = rueckfluss.gruppe_falsch(doc) + rueckfluss.gruppe_falsch(ziel)    # Parameter nach „Abhängigkeiten“
    plan["param_fehlen"] = parameter_fehlen(doc)                                      # in unserem Modell anlegen
    plan["alte_parameter"] = alte_parameter(ziel)                                     # im S&D-Modell entfernen
    plan["w_aenderungen"] = sum(len(plan[k]) for k in ("w_geaendert", "w_neu", "w_weg", "w_nachziehen"))
    plan["sd_aenderungen"] = (len(plan["geaendert"]) + len(plan["neu"]) + len(plan["weg"]) + len(plan["nachziehen"])
                              + plan["w_aenderungen"])
    plan["nichts"] = not (plan["sd_aenderungen"] or plan["uebernehmen"] or plan["gruppe"] or plan["param_fehlen"]
                          or plan["alte_parameter"])
    return plan


def plan_kacheln(plan):
    """[(Zahl, Bezeichnung)] für die Vorschau."""
    return [(len(plan["uebernehmen"]), "zu uns"), (len(plan["geaendert"]), "ersetzen"), (len(plan["neu"]), "neu"),
            (len(plan["weg"]), "entfällt"), (plan["unveraendert"], "unverändert")]


def plan_details(plan):
    """Kurze Zusatzzeilen zur Vorschau – nur, was vorkommt."""
    def nr(liste):
        n = [z.nummer for z in liste][:10]
        return ", ".join(n) + (" …" if len(liste) > 10 else "")
    zeilen = []
    for k, text in (("uebernehmen", "Zu uns"), ("geaendert", "Ersetzen"), ("neu", "Neu"), ("weg", "Entfällt")):
        if plan[k]:
            zeilen.append("%s: %s" % (text, nr(plan[k])))
    if plan["w_aenderungen"]:
        zeilen.append("Weitere Elemente: %d geändert · %d neu · %d entfällt · %d Hinweise leeren" % (
            len(plan["w_geaendert"]), len(plan["w_neu"]), len(plan["w_weg"]), len(plan["w_nachziehen"])))
    if plan["nachziehen"]:
        zeilen.append("Werte nachtragen bzw. Hinweise leeren: %d" % len(plan["nachziehen"]))
    if plan["param_fehlen"]:
        zeilen.append("Bei uns anlegen: %s" % ", ".join(plan["param_fehlen"]))
    if plan["alte_parameter"]:
        zeilen.append("Alte Parameter entfernen: %s" % ", ".join(plan["alte_parameter"]))
    if plan["gruppe"]:
        zeilen.append("%d Parameter nach „Abhängigkeiten“" % plan["gruppe"])
    return "\n".join(zeilen)


SCHRITTE_AKTUALISIEREN = ["S&D-Modell sichern (Excel, JSON)", "Prüfung der Architektur zu uns übernehmen",
                          "Parameter angleichen", "Betroffene Elemente im S&D-Modell auschecken",
                          "S&D-Modell: ersetzen, ergänzen, „Entfällt“ markieren"]


def ausfuehren(doc, plan, sicherung_basis, melden=lambda i: None):
    """Plan umsetzen: erst Sicherung des S&D-Modells (Excel, JSON), dann übernehmen, dann nur die Änderungen im
    S&D-Modell. melden(i): Schritt i aus SCHRITTE_AKTUALISIEREN beginnt.
    Speichern bzw. Synchronisieren macht der Benutzer selbst – so entsteht in ACC die nächste Version."""
    from . import sicherung
    ziel = plan["ziel"]
    if ziel.IsReadOnly:
        raise ValueError("„%s“ ist schreibgeschützt geöffnet." % ziel.Title)
    melden(0)
    ordner, n = sicherung.sichern(ziel, sicherung_basis)
    erg = {"sicherung": ordner, "gesichert": n, "unveraendert": plan["unveraendert"],
           "geaendert": 0, "neu": 0, "entfaellt": 0, "geloescht": 0, "nachgezogen": 0, "gesperrt": {}}
    melden(1)
    erg["uebernommen"], _, erg["gesperrt_uns"] = uebernehmen(doc, plan["zeilen"], True, True, False)
    melden(2)
    for d in (doc, ziel):                       # DBK-Parameter in „Abhängigkeiten“
        if rueckfluss.gruppe_falsch(d):
            with _transaktion(d, "DBK: Parameter nach Abhängigkeiten") as t:
                t.Start()
                rueckfluss.gruppe_angleichen(d)
                t.Commit()
    erg["alte_entfernt"] = []
    if not plan["sd_aenderungen"] and not plan["alte_parameter"]:
        melden(len(SCHRITTE_AKTUALISIEREN))
        return erg
    mit_arc = (plan["geaendert"] + plan["weg"] + [z for z, _ in plan["nachziehen"]] +
               plan["w_geaendert"] + plan["w_weg"] + plan["w_nachziehen"])
    melden(3)
    frei, gesperrt = _bearbeitbar(ziel, [z.arc.Id for z in mit_arc])
    erg["gesperrt"] = dict((z.nummer, gesperrt[eid(z.arc.Id)]) for z in mit_arc if eid(z.arc.Id) in gesperrt)
    for k in ("w_geaendert", "w_neu", "w_entfaellt", "w_geloescht", "nicht_kopiert"):
        erg[k] = 0
    melden(4)
    with _transaktion(ziel, "DBK: S&D zurückspielen") as t:
        t.Start()
        rueckfluss.parameter_sicherstellen(ziel, [ziel.Settings.Categories.get_Item(GM)], PARAM_EXPORT)
        _weitere_binden(ziel, doc, [z.unser for z in plan["w_neu"] + plan["w_geaendert"]])
        for z, werte in plan["nachziehen"]:
            if eid(z.arc.Id) in frei:
                for g, w in werte.items():
                    _setzen(z.arc, g, w)
                erg["nachgezogen"] += 1
        for z in plan["w_nachziehen"]:          # weitere Elemente: Hinweis der letzten Runde leeren
            if eid(z.arc.Id) in frei:
                _setzen(z.arc, AENDERUNG_GUID, "")
        ersetzen = [z for z in plan["geaendert"] if eid(z.arc.Id) in frei]
        w_ersetzen = [z for z in plan["w_geaendert"] if eid(z.arc.Id) in frei]
        kopien, erg["nicht_kopiert"] = _kopieren(
            doc, [z.unser for z in ersetzen + plan["neu"] + w_ersetzen + plan["w_neu"]], ziel)
        for z in ersetzen + w_ersetzen:
            k = kopien.get(z.unser.UniqueId)
            if k is None:
                continue
            _setzen(k, ID_GUID, z.unser.UniqueId)
            if isinstance(z, Zeile):
                _setzen(k, KOMMENTAR_GUID, z.kommentar_arc)
                _setzen(k, AENDERUNG_GUID, z.aenderung + " – bitte erneut prüfen")
                erg["geaendert"] += 1
            else:
                _setzen(k, AENDERUNG_GUID, z.aenderung)
                erg["w_geaendert"] += 1
            if z.arc.IsValidObject:             # kann schon mit einem anderen Element weggefallen sein
                ziel.Delete(z.arc.Id)
        for z in plan["neu"] + plan["w_neu"]:
            k = kopien.get(z.unser.UniqueId)
            if k is not None:
                _setzen(k, ID_GUID, z.unser.UniqueId)
                _setzen(k, AENDERUNG_GUID, "Neu")
                erg["neu" if isinstance(z, Zeile) else "w_neu"] += 1
        for z in plan["weg"] + plan["w_weg"]:
            if eid(z.arc.Id) not in frei or not z.arc.IsValidObject:
                continue
            vorsilbe = "" if isinstance(z, Zeile) else "w_"
            if _text(z.arc, AENDERUNG_GUID).startswith("Entfällt"):
                ziel.Delete(z.arc.Id)             # war schon eine Runde „Entfällt“
                erg[vorsilbe + "geloescht"] += 1
            else:
                _setzen(z.arc, AENDERUNG_GUID, "Entfällt")
                erg[vorsilbe + "entfaellt"] += 1
        # Alte Parameter erst entfernen, wenn alle Werte daraus übertragen sind (kein betroffenes Element gesperrt)
        if plan["alte_parameter"] and not any(eid(z.arc.Id) not in frei for z, _ in plan["nachziehen"]):
            erg["alte_entfernt"] = alte_parameter_entfernen(ziel)
        t.Commit()
    _merker(doc, {"ansicht": plan["ansicht"].Name, "sd_modell": ziel.Title, "zeit": time.strftime("%d.%m.%Y %H:%M")})
    melden(len(SCHRITTE_AKTUALISIEREN))
    return erg
