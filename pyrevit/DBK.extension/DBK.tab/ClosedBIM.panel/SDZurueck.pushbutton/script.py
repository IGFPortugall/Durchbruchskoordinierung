# -*- coding: utf-8 -*-
"""S&D zurückspielen: das in Revit geöffnete S&D-Modell auf unseren Stand bringen – nur Änderungen.

Speichern bzw. Synchronisieren macht der Benutzer selbst; so entsteht in ACC die nächste Version derselben Datei."""
from pyrevit import revit, forms
import dbk_revit
from dbk_revit import closedbim

doc = revit.doc
titel = "S&D zurückspielen"
wahl = closedbim.auswahl(doc, titel, nur_geoeffnet=True)
if wahl:
    ziel, ansicht = wahl
    if forms.alert(
            "„%s“ auf den Stand von „%s“ bringen?\n\n"
            "1. Freigaben und Kommentare der Architektur in unser Modell übernehmen\n"
            "2. Im S&D-Modell nur Änderungen: geänderte Durchbrüche ersetzen, neue hinzufügen, fehlende als "
            "„Entfällt“ markieren – alle anderen bleiben unangetastet\n\n"
            "Gespeichert bzw. synchronisiert wird nicht – das machst du danach selbst im S&D-Modell.\n"
            "Elemente, die gerade jemand anderes bearbeitet, werden ausgelassen und gemeldet."
            % (ziel.Title, ansicht.Name), title=titel, yes=True, no=True):
        with forms.ProgressBar(title="%s …" % titel, indeterminate=True) as pb:
            def melden(t):
                pb.title = t
            e = closedbim.zurueckspielen(doc, ziel, ansicht, melden)
        gesperrt = e["gesperrt"]
        forms.alert(
            "S&D-Modell „%s“ aktualisiert (noch nicht gespeichert):\n\n"
            "%d unverändert (davon %d mit nachgetragenen Werten)\n%d geändert – ersetzt, „bitte erneut prüfen“\n"
            "%d neu\n%d als „Entfällt“ markiert, %d gelöscht (waren schon „Entfällt“)\n\n"
            "In unser Modell übernommen: %d Durchbrüche%s%s\n\n"
            "Jetzt im S&D-Modell speichern bzw. synchronisieren – dann hat ACC die nächste Version."
            % (ziel.Title, e["unveraendert"], e["nachgezogen"], e["geaendert"], e["neu"], e["entfaellt"], e["geloescht"],
               e["uebernommen"], (", %d bei uns gesperrt" % e["gesperrt_uns"]) if e["gesperrt_uns"] else "",
               ("\n\nAusgelassen, weil gerade in Bearbeitung:\n" +
                "\n".join("%s – %s" % (n, b) for n, b in sorted(gesperrt.items())[:15]) +
                ("\n…" if len(gesperrt) > 15 else "")) if gesperrt else ""),
            title=titel)
