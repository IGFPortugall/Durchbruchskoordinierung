# -*- coding: utf-8 -*-
"""Durchbruchsprüfung: eigenes Fenster neben Revit (Prüfen, Freigeben, Chat – wie im Viewer, mit Revit-Auswahl verbunden)."""
from pyrevit import revit
import dbk_revit
from dbk_revit import pruefleiste

pruefleiste.oeffnen(revit.doc)
