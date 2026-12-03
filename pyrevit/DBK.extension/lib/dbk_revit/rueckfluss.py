# -*- coding: utf-8 -*-
"""Prüfstatus zurück in die Durchbruchsfamilien schreiben (Shared-Parameter, Gruppe „DBK“).

Damit lässt sich in Revit nach Status filtern, einfärben und beschriften. Geschrieben wird nur
an Durchbrüchen der eigenen Firma (dem einreichenden Modell) und nur, wenn sich ein Wert
geändert hat. Die Parameter haben feste GUIDs – so sind sie in jedem Modell und bei jedem
Kollegen dieselben, egal wer sie zuerst angelegt hat.
"""
from __future__ import unicode_literals

import io
import os
import time

from System import DateTime, Guid
from Autodesk.Revit import DB

from .sammeln import eid

GRUPPE = "DBK"
# (Name, GUID, Beschreibung, von Hand änderbar, Datentyp) – Werte aus dem Viewer/Projektordner
PARAMETER = [
    ("DBK_Status", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c301", "Status der Durchbruchsprüfung", False, "TEXT"),
    ("DBK_Kommentar", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c302", "Letzter Kommentar", False, "TEXT"),
    ("DBK_Datum", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c303", "Datum und Uhrzeit der letzten Entscheidung", False, "TEXT"),
    ("DBK_Entschieden_Rolle", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c304", "Rolle der maßgeblichen Entscheidung", False, "TEXT"),
    ("DBK_Entschieden_Person", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c305", "Person (Firma) der maßgeblichen Entscheidung", False, "TEXT"),
]
# Closed BIM (S&D-Modell für die Architektur, in Revit geprüft): Kennung, Prüfwerte der Architektur, unsere Änderung
PARAMETER_ID = ("DBK_ID", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c306", "Kennung des Durchbruchs im Ursprungsmodell – nicht ändern", False, "TEXT")
PARAMETER_SD = [
    ("DBK_ARC_Freigabe", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c307", "Architektur: Durchbruch freigegeben (leer = noch nicht geprüft)", True, "YESNO"),
    ("DBK_ARC_Kommentar", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c308", "Architektur: Kommentar, Rückfrage oder Grund der Ablehnung", True, "TEXT"),
    ("DBK_Aenderung", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c309", "Für die Architektur: Neu / Geändert (Lage, Größe, Typ) / Entfällt – leer, wenn nichts zu tun ist", False, "TEXT"),
]
DATEI = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DBK", "dbk_parameter.txt")


def _datei_schreiben(pfad=DATEI):
    """Shared-Parameter-Datei mit festen GUIDs neu schreiben (auch „von Hand änderbar“ steht fest darin).
    Format wie von Revit selbst geschrieben: UTF-16 mit BOM, CRLF, Tabulatoren."""
    if not os.path.isdir(os.path.dirname(pfad)):
        os.makedirs(os.path.dirname(pfad))
    zeilen = ["# This is a Revit shared parameter file.", "# Do not edit manually.",
              "*META\tVERSION\tMINVERSION", "META\t2\t1", "*GROUP\tID\tNAME", "GROUP\t1\t%s" % GRUPPE,
              "*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\tVISIBLE\tDESCRIPTION\tUSERMODIFIABLE\tHIDEWHENNOVALUE"]
    for name, guid, beschreibung, aenderbar, typ in PARAMETER + [PARAMETER_ID] + PARAMETER_SD:
        zeilen.append("PARAM\t%s\t%s\t%s\t\t1\t1\t%s\t%d\t0" % (guid, name, typ, beschreibung, 1 if aenderbar else 0))
    with io.open(pfad, "w", encoding="utf-16", newline="") as f:     # newline="": Zeilenenden nicht verdoppeln
        f.write("\r\n".join(zeilen) + "\r\n")
    return pfad


PARAMETERGRUPPE = DB.GroupTypeId.Constraints      # in Revit „Abhängigkeiten“
DBK_NAMEN = set(p[0] for p in PARAMETER + [PARAMETER_ID] + PARAMETER_SD)


def _gebunden(doc):
    namen = set()
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        namen.add(it.Key.Name)
    return namen


def gruppe_falsch(doc):
    """Wie viele DBK-Parameter liegen nicht in „Abhängigkeiten“? (ändert nichts)"""
    n = 0
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        d = it.Key
        if d.Name in DBK_NAMEN and isinstance(d, DB.InternalDefinition) and d.GetGroupTypeId() != PARAMETERGRUPPE:
            n += 1
    return n


def gruppe_angleichen(doc):
    """Alle DBK-Parameter in die Gruppe „Abhängigkeiten“ legen (auch früher unter „Daten“ angelegte).
    In einer Transaktion aufrufen. Gibt die Anzahl verschobener Parameter zurück."""
    n = 0
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        d = it.Key
        if d.Name in DBK_NAMEN and isinstance(d, DB.InternalDefinition) and d.GetGroupTypeId() != PARAMETERGRUPPE:
            try:
                d.SetGroupTypeId(PARAMETERGRUPPE)
                n += 1
            except Exception:
                pass
    return n


def _kategorien_ergaenzen(doc, namen, kategorien):
    """Schon gebundene Parameter (namen) zusätzlich an fehlende Kategorien binden. Gibt die Anzahl erweiterter."""
    ids = dict((eid(k.Id), k) for k in kategorien if k.AllowsBoundParameters)
    erweitern = []
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        d, b = it.Key, it.Current
        if d.Name not in namen or not isinstance(b, DB.InstanceBinding):
            continue
        da = set(eid(c.Id) for c in b.Categories)
        fehlt = [k for i, k in ids.items() if i not in da]
        if fehlt:
            erweitern.append((d, b, fehlt))
    for d, b, fehlt in erweitern:
        cats = doc.Application.Create.NewCategorySet()
        for c in b.Categories:
            cats.Insert(c)
        for k in fehlt:
            cats.Insert(k)
        doc.ParameterBindings.ReInsert(d, doc.Application.Create.NewInstanceBinding(cats), PARAMETERGRUPPE)
    return len(erweitern)


def parameter_sicherstellen(doc, kategorien, liste=None):
    """Legt DBK-Parameter an und bindet sie an die gegebenen Kategorien – Gruppe „Abhängigkeiten“. Schon angelegte
    Parameter werden um fehlende Kategorien erweitert (z. B. Leerrohre im S&D-Modell).
    liste: welche (Standard: die des Viewers, PARAMETER). Muss in einer Transaktion laufen.
    Gibt die Anzahl neu gebundener Parameter zurück."""
    app = doc.Application
    kategorien = list(kategorien)
    vorhanden = _gebunden(doc)
    liste = PARAMETER if liste is None else liste
    gruppe_angleichen(doc)
    _kategorien_ergaenzen(doc, set(p[0] for p in liste if p[0] in vorhanden), kategorien)
    if all(p[0] in vorhanden for p in liste):
        return 0
    # Jedes Mal ein neuer Dateiname: Revit merkt sich sonst eine einmal fehlerhaft gelesene Datei
    pfad = _datei_schreiben(os.path.join(os.path.dirname(DATEI), "dbk_parameter_%d.txt" % int(time.time() * 1000)))
    alt = app.SharedParametersFilename
    app.SharedParametersFilename = pfad
    neu = 0
    try:
        defs = app.OpenSharedParameterFile()
        grp = defs.Groups.get_Item(GRUPPE)
        cats = app.Create.NewCategorySet()
        for k in kategorien:
            if k.AllowsBoundParameters:
                cats.Insert(k)
        for name, guid, beschreibung, aenderbar, typ in liste:
            if name in vorhanden:
                continue
            d = grp.Definitions.get_Item(name)
            if doc.ParameterBindings.Insert(d, app.Create.NewInstanceBinding(cats), PARAMETERGRUPPE):
                neu += 1
    finally:
        app.SharedParametersFilename = alt or ""
        try:
            os.remove(pfad)
        except Exception:
            pass
    return neu


def _zeit(iso):
    try:
        return DateTime.Parse(iso).ToLocalTime().ToString("dd.MM.yyyy HH:mm")
    except Exception:
        return iso or ""


def werte(z, oid):
    """{Parametername: Text} für einen Durchbruch nach dem aktuellen Prüfstand."""
    o = z.objekte[oid]
    p = z.projekt
    gs = z.gesamtstatus(oid)
    namen = dict((s["id"], s.get("name") or s["id"]) for s in p.status)
    if o.entfaellt:
        status = "Entfällt"
    elif gs["status"] == "in_pruefung":
        status = "In Prüfung"
    else:
        status = namen.get(gs["status"], gs["status"])
    # maßgebliche Entscheidung: die den Gesamtstatus bestimmt (blockierend bzw. letzte Freigabe), sonst die letzte
    gueltig = [(r, o.gueltige_entscheidung(r)) for r in gs["rollen"]]
    gueltig = [(r, e) for r, e in gueltig if e is not None]
    if gs["wirkung"] == "blockiert":
        gueltig = [(r, e) for r, e in gueltig if p.wirkung(e["daten"]["wert"]) == "blockiert"]
    entscheidung = sorted(gueltig, key=lambda x: (x[1]["zeit"], x[1]["firma"], x[1]["seq"]))[-1][1] if gueltig else None
    kommentar = ""
    for e in reversed(o.verlauf):
        t = (e.get("daten") or {}).get("kommentar") or (e.get("daten") or {}).get("text")
        if t:
            kommentar = t
            break
    rollen = dict((r["id"], r.get("name") or r["id"]) for r in p.rollen)
    return {
        "DBK_Status": status,
        "DBK_Kommentar": kommentar,
        "DBK_Datum": _zeit(entscheidung["zeit"]) if entscheidung else "",
        "DBK_Entschieden_Rolle": rollen.get(entscheidung["rolle"], entscheidung["rolle"]) if entscheidung else "",
        "DBK_Entschieden_Person": ("%s (%s)" % (entscheidung["name"], entscheidung["firma"])) if entscheidung else "",
    }


def aktualisieren(doc, plan, z, firma):
    """Schreibt die DBK-Parameter an allen eigenen, eingereichten Durchbrüchen. Gibt (geändert, übersprungen) zurück."""
    eigene = [(oid, i) for oid, i in plan.element_ids.items()
              if oid in z.objekte and z.objekte[oid].besitzer == firma]
    if not eigene:
        return 0, 0
    geaendert = uebersprungen = 0
    with DB.Transaction(doc, "DBK: Prüfstatus übernehmen") as t:
        t.Start()
        kategorien = {}
        for _, i in eigene:
            e = doc.GetElement(i)
            if e is not None and e.Category is not None:
                kategorien[eid(e.Category.Id)] = e.Category
        parameter_sicherstellen(doc, kategorien.values())
        for oid, i in eigene:
            e = doc.GetElement(i)
            if e is None:
                continue
            if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, i) == DB.CheckoutStatus.OwnedByOtherUser:
                uebersprungen += 1
                continue
            neu = False
            for name, wert in werte(z, oid).items():
                par = e.LookupParameter(name)
                if par is None or par.StorageType != DB.StorageType.String:
                    continue
                if (par.AsString() or "") != wert:
                    par.Set(wert)
                    neu = True
            geaendert += 1 if neu else 0
        if geaendert:
            t.Commit()
        else:
            t.RollBack()
    return geaendert, uebersprungen
