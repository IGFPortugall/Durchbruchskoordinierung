# -*- coding: utf-8 -*-
"""S&D abgleichen: verknüpftes S&D-Modell der Architektur vergleichen, Freigaben und Kommentare übernehmen."""
from pyrevit import revit
import dbk_revit
from dbk_revit import closedbim

doc = revit.doc
wahl = closedbim.auswahl(doc, "S&D abgleichen")
if wahl:
    link, ansicht = wahl
    closedbim.abgleich_fenster(revit.uidoc, link, closedbim.sd_in_ansicht(doc, ansicht))
