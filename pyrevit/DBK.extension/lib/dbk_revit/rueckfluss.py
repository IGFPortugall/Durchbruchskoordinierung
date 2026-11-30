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

from System import DateTime, Guid
from Autodesk.Revit import DB

from .sammeln import eid

GRUPPE = "DBK"
PARAMETER = [
    ("DBK_Status", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c301", "Status der Durchbruchsprüfung"),
    ("DBK_Kommentar", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c302", "Letzter Kommentar"),
    ("DBK_Datum", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c303", "Datum und Uhrzeit der letzten Entscheidung"),
    ("DBK_Entschieden_Rolle", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c304", "Rolle der maßgeblichen Entscheidung"),
    ("DBK_Entschieden_Person", "6a1f4b2c-0d3e-4c5a-9b61-7e2f80a1c305", "Person (Firma) der maßgeblichen Entscheidung"),
]
DATEI = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DBK", "dbk_parameter.txt")


def _gebunden(doc):
    namen = set()
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        namen.add(it.Key.Name)
    return namen


def parameter_sicherstellen(doc, kategorien):
    """Legt die DBK-Parameter an und bindet sie an die Kategorien der Durchbruchsfamilien.
    Muss in einer Transaktion laufen. Gibt die Anzahl neu gebundener Parameter zurück."""
    app = doc.Application
    vorhanden = _gebunden(doc)
    if all(n in vorhanden for n, _, _ in PARAMETER):
        return 0
    if not os.path.isdir(os.path.dirname(DATEI)):
        os.makedirs(os.path.dirname(DATEI))
    if not os.path.isfile(DATEI):
        io.open(DATEI, "w", encoding="utf-8").close()
    alt = app.SharedParametersFilename
    app.SharedParametersFilename = DATEI
    neu = 0
    try:
        defs = app.OpenSharedParameterFile()
        grp = defs.Groups.get_Item(GRUPPE) or defs.Groups.Create(GRUPPE)
        cats = app.Create.NewCategorySet()
        for k in kategorien:
            if k.AllowsBoundParameters:
                cats.Insert(k)
        for name, guid, beschreibung in PARAMETER:
            if name in vorhanden:
                continue
            d = grp.Definitions.get_Item(name)
            if d is None:
                opt = DB.ExternalDefinitionCreationOptions(name, DB.SpecTypeId.String.Text)
                opt.GUID = Guid(guid)
                opt.Description = beschreibung
                opt.UserModifiable = False      # wird vom Werkzeug gesetzt, nicht von Hand
                d = grp.Definitions.Create(opt)
            if doc.ParameterBindings.Insert(d, app.Create.NewInstanceBinding(cats), DB.GroupTypeId.Data):
                neu += 1
    finally:
        app.SharedParametersFilename = alt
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
