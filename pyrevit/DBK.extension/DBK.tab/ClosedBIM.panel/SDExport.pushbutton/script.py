# -*- coding: utf-8 -*-
"""S&D exportieren: Durchbrüche einer 3D-Ansicht als eigenes Revit-Projekt für die Architektur."""
import os
from pyrevit import revit, forms
import dbk_revit
from dbk_revit import closedbim

doc = revit.doc
ansichten = closedbim.ansichten_3d(doc)
zuletzt = closedbim._merker(doc).get("ansicht")
namen = sorted([v.Name for v in ansichten], key=lambda n: (n != zuletzt, n))
wahl = forms.SelectFromList.show(namen, title="S&D exportieren – welche 3D-Ansicht zeigt die Durchbrüche?",
                                 button_name="Weiter", multiselect=False, width=520)
if wahl:
    ansicht = next(v for v in ansichten if v.Name == wahl)
    n = len(closedbim.sd_in_ansicht(doc, ansicht))
    if not n:
        forms.alert("In „%s“ ist kein Durchbruch (Allgemeines Modell) sichtbar." % wahl, title="S&D exportieren")
    else:
        standard = "%s_SD.rvt" % "".join(c if c.isalnum() or c in "-_ " else "_" for c in doc.Title).strip()
        pfad = forms.save_file(file_ext="rvt", default_name=standard, title="S&D-Modell speichern unter")
        if pfad:
            with forms.ProgressBar(title="S&D exportieren – %d Durchbrüche …" % n, indeterminate=True) as pb:
                def melden(t):
                    pb.title = t
                ergebnis = closedbim.exportieren(doc, ansicht, pfad, melden)
            forms.alert("%d Durchbrüche mit %d Ebenen gespeichert:\n%s\n\n%d davon mit DBK_ID (Kennung unseres Originals).\n\n"
                        "Diese Datei der Architektur geben (z. B. in die Cloud laden). Dort DBK_Status und DBK_Kommentar "
                        "eintragen lassen, zurück bei uns verknüpfen (Ursprung zu Ursprung) und „S&D abgleichen“."
                        % (ergebnis["anzahl"], ergebnis["ebenen"], ergebnis["pfad"], ergebnis["zugeordnet"]),
                        title="S&D exportieren")
