# -*- coding: utf-8 -*-
"""Unstimmigkeiten anzeigen: freies Fenster neben Revit – Abgleich mit dem S&D-Modell, Prüfung übernehmen."""
import dbk_revit
from dbk_revit import closedbim_ablauf

closedbim_ablauf.unstimmigkeiten(__revit__)
