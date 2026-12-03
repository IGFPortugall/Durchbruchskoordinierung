# -*- coding: utf-8 -*-
"""Closed BIM – Bedienung in eigenen Fenstern (keine pyRevit-Dialoge).

  Ablauf                    Dialog mit den vier Schritten und dem Stand; startet die anderen Fenster
  S&D-Modell exportieren    Fenster: aktualisieren (Vorschau → Sicherung → nur Änderungen) oder neue Revit-Datei
  Unstimmigkeiten anzeigen  freies Fenster neben Revit: Liste, Filter, „In Revit markieren“ (Fenster bleibt offen),
                            Freigaben und Kommentare übernehmen
"""
from __future__ import unicode_literals

import os
import traceback

import clr
clr.AddReference("PresentationFramework")     # WPF zuerst laden – im frischen Knopf-Lauf ist es noch nicht da
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
import System
from System.Windows import Visibility
from System.Windows.Media import SolidColorBrush, Color

from . import closedbim
from .fenster import Fenster, Warteschlange, besitzer, datei_speichern, ordner_waehlen

SCHLUESSEL_UNSTIMMIG = "DBK_Unstimmigkeiten_Fenster"
ROT = SolidColorBrush(Color.FromRgb(163, 45, 45))
DUNKEL = SolidColorBrush(Color.FromRgb(63, 63, 70))
GRUEN = SolidColorBrush(Color.FromRgb(59, 109, 17))


def _sichtbar(el, an):
    el.Visibility = Visibility.Visible if an else Visibility.Collapsed


def _ansicht_waehlen(combo, doc):
    """3D-Ansichten in die Auswahl, die zuletzt benutzte vorgewählt. Gibt die Liste der Ansichten."""
    ansichten = closedbim.ansichten_3d(doc)
    zuletzt = closedbim._merker(doc).get("ansicht")
    combo.ItemsSource = [v.Name for v in ansichten]
    namen = [v.Name for v in ansichten]
    combo.SelectedIndex = namen.index(zuletzt) if zuletzt in namen else -1
    return ansichten


# ------------------------------------------------------------------ S&D-Modell exportieren

class ExportFenster(object):
    """Aktualisieren (Normalfall) oder neue Revit-Datei – alles in einem Fenster mit Vorschau und Ergebnis."""

    def __init__(self, uiapp, modus="aktualisieren"):
        self.uiapp = uiapp
        self.doc = uiapp.ActiveUIDocument.Document
        self.f = f = Fenster("sd_export.xaml", besitzer(uiapp))
        self.plan, self.quellen = None, []
        self.ansichten = _ansicht_waehlen(f.c_ansicht, self.doc)
        m = closedbim._merker(self.doc)
        f.e_sicherung.Text = m.get("sicherung_ordner") or ""
        name = "%s_SD.rvt" % "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.doc.Title).strip()
        f.e_pfad.Text = os.path.join(os.path.dirname(m["datei"]) if m.get("datei") else
                                     os.path.join(os.path.expanduser("~"), "Documents"), name)
        f.o_neu.IsChecked = modus == "neu"
        f.o_aktualisieren.IsChecked = modus != "neu"
        f.o_aktualisieren.Checked += lambda s, a: self.modus_zeigen()
        f.o_neu.Checked += lambda s, a: self.modus_zeigen()
        f.c_ansicht.SelectionChanged += lambda s, a: self.ansicht_gewechselt()
        f.c_modell.SelectionChanged += lambda s, a: self.zuruecksetzen()
        f.b_sicherung.Click += lambda s, a: self._ordner()
        f.b_pfad.Click += lambda s, a: self._pfad()
        f.b_vorschau.Click += lambda s, a: self.vorschau()
        f.b_los.Click += lambda s, a: self.los()
        f.b_zu.Click += lambda s, a: f.schliessen()
        self.ansicht_gewechselt()

    # -- Zustand

    @property
    def neu(self):
        return bool(self.f.o_neu.IsChecked)

    def ansicht(self):
        i = self.f.c_ansicht.SelectedIndex
        return self.ansichten[i] if 0 <= i < len(self.ansichten) else None

    def ziel(self):
        i = self.f.c_modell.SelectedIndex
        return self.quellen[i][1] if 0 <= i < len(self.quellen) else None

    def ansicht_gewechselt(self):
        a = self.ansicht()
        unsere = closedbim.sd_in_ansicht(self.doc, a) if a else []
        self.anzahl = len(unsere)
        self.quellen = closedbim.sd_quellen(self.doc, unsere, nur_geoeffnet=True) if a else []
        self.alle_quellen = closedbim.sd_quellen(self.doc, unsere) if a else []
        self.f.c_modell.ItemsSource = ["%s – %d Durchbrüche, %d aus diesem Modell" % (b.replace("  (geöffnet)", ""), n, t)
                                       for b, _, _, n, t in self.quellen]
        self.f.c_modell.SelectedIndex = 0 if self.quellen else -1
        self.modus_zeigen()

    def zuruecksetzen(self):
        self.plan = None
        self.f.t_vorschau_titel.Text = "Vorschau"
        self.f.t_vorschau.Foreground = DUNKEL
        self.f.t_vorschau.Text = ("„Erstellen“ legt die neue Revit-Datei an." if self.neu else
                                  "„Vorschau“ zeigt, was sich ändert – noch ohne etwas zu ändern.")
        self.f.b_los.IsEnabled = self.neu

    def modus_zeigen(self):
        f, neu = self.f, self.neu
        for el in (f.l_modell, f.c_modell, f.l_sicherung, f.e_sicherung, f.b_sicherung, f.b_vorschau):
            _sichtbar(el, not neu)
        for el in (f.l_pfad, f.e_pfad, f.b_pfad):
            _sichtbar(el, neu)
        f.b_los.Content = "Erstellen" if neu else "Aktualisieren"
        hinweis = []
        if self.ansicht() is None:
            hinweis.append("Bitte die 3D-Ansicht wählen, in der unsere Durchbrüche sichtbar sind.")
        else:
            hinweis.append("%d Durchbrüche in der Ansicht." % self.anzahl)
        if not neu and not self.quellen and self.ansicht() is not None:
            hinweis.append("Kein passendes S&D-Modell geöffnet – das S&D-Modell aus ACC in Revit öffnen, zurück in unser "
                           "Modell wechseln und dieses Fenster neu öffnen.")
        if neu and self.alle_quellen:
            hinweis.append("Für diese Durchbrüche gibt es schon ein S&D-Modell (%s). Eine neue Datei ist nur beim ersten "
                           "Mal nötig – sonst geht die Prüfung der Architektur verloren. Meist ist „Aktualisieren“ richtig."
                           % self.alle_quellen[0][0])
        f.t_hinweis.Text = "\n".join(hinweis)
        self.zuruecksetzen()

    # -- Eingaben

    def _ordner(self):
        o = ordner_waehlen("Ordner für die Sicherungen der S&D-Modelle", self.f.e_sicherung.Text)
        if o:
            self.f.e_sicherung.Text = o

    def _pfad(self):
        p = datei_speichern("S&D-Modell speichern unter", os.path.basename(self.f.e_pfad.Text),
                            os.path.dirname(self.f.e_pfad.Text))
        if p:
            self.f.e_pfad.Text = p

    # -- Ablauf

    def _lauf(self, text):
        _sichtbar(self.f.k_lauf, bool(text))
        self.f.t_status.Text = text or ""
        for b in (self.f.b_vorschau, self.f.b_los, self.f.b_zu):
            b.IsEnabled = not text
        self.f.rendern()

    def _ergebnis(self, titel, text, farbe=None):
        self.f.t_vorschau_titel.Text = titel
        self.f.t_vorschau.Text = text
        self.f.t_vorschau.Foreground = farbe or DUNKEL

    def _fehler(self, e):
        print(traceback.format_exc())
        self._ergebnis("Fehler", unicode(e), ROT)

    def vorschau(self):
        ziel, ansicht = self.ziel(), self.ansicht()
        if ziel is None or ansicht is None:
            self._ergebnis("Vorschau", "Bitte 3D-Ansicht und geöffnetes S&D-Modell wählen.", ROT)
            return
        try:
            self._lauf("Vergleichen …")
            self.plan = closedbim.planen(self.doc, ziel, ansicht)
        except Exception as e:
            self._fehler(e)
            return
        finally:
            self._lauf(None)
        if self.plan["nichts"]:
            self._ergebnis("Nichts zu tun", "„%s“ ist auf dem Stand von „%s“ – %d Durchbrüche stimmen in Lage, Größe, "
                           "Typ, Freigabe und Kommentar überein." % (ziel.Title, ansicht.Name, self.plan["unveraendert"]), GRUEN)
            self.f.b_los.IsEnabled = False
            return
        self._ergebnis("Vorschau – noch nichts geändert", closedbim.plan_text(self.plan) +
                       "\n\n„Aktualisieren“ sichert zuerst das S&D-Modell (Excel, JSON, PDF), dann übernimmt und ändert es. "
                       "Gespeichert bzw. synchronisiert wird nicht.")
        self.f.b_los.IsEnabled = True

    def los(self):
        if self.neu:
            self._neu()
        else:
            self._aktualisieren()

    def _aktualisieren(self):
        if self.plan is None:
            self.vorschau()
            return
        basis = self.f.e_sicherung.Text.strip()
        if not basis or not os.path.isdir(basis):
            basis = ordner_waehlen("Ordner für die Sicherungen der S&D-Modelle")
            if not basis:
                return
            self.f.e_sicherung.Text = basis
        closedbim._merker(self.doc, {"sicherung_ordner": basis})
        try:
            e = closedbim.ausfuehren(self.doc, self.plan, basis, self._lauf)
        except Exception as ex:
            self._fehler(ex)
            return
        finally:
            self._lauf(None)
        g = e["gesperrt"]
        self._ergebnis(
            "Erledigt – jetzt im S&D-Modell synchronisieren",
            "Sicherung (%d Durchbrüche): %s%s\n\nIn unser Modell übernommen: %d%s\n\n"
            "S&D-Modell „%s“ (noch nicht gespeichert):\n  %d geändert – ersetzt\n  %d neu\n  %d „Entfällt“, %d gelöscht\n"
            "  %d Werte nachgetragen%s\n\nWenn etwas nicht stimmt: S&D-Modell schließen, ohne zu speichern."
            % (e["gesichert"], e["sicherung"], ("\nPDF nicht möglich: %s" % e["pdf_fehler"]) if e["pdf_fehler"] else "",
               e["uebernommen"], (" (%d bei uns gesperrt)" % e["gesperrt_uns"]) if e["gesperrt_uns"] else "",
               self.plan["ziel"].Title, e["geaendert"], e["neu"], e["entfaellt"], e["geloescht"], e["nachgezogen"],
               ("\n\nAusgelassen, weil gerade in Bearbeitung: " +
                ", ".join("%s (%s)" % (n, b) for n, b in sorted(g.items())[:12]) + (" …" if len(g) > 12 else "")) if g else ""),
            GRUEN)
        self.plan = None
        self.f.b_los.IsEnabled = False

    def _neu(self):
        ansicht, pfad = self.ansicht(), self.f.e_pfad.Text.strip()
        if ansicht is None or not pfad.lower().endswith(".rvt"):
            self._ergebnis("Angaben fehlen", "Bitte 3D-Ansicht und Speicherort (….rvt) angeben.", ROT)
            return
        try:
            e = closedbim.exportieren(self.doc, ansicht, pfad, self._lauf)
        except Exception as ex:
            self._fehler(ex)
            return
        finally:
            self._lauf(None)
        self._ergebnis("Erstellt", "%d Durchbrüche mit %d Ebenen gespeichert:\n%s\n\nNächste Schritte: Datei einmal in ACC "
                       "ablegen · Architektur prüft (DBK_ARC_Freigabe, DBK_ARC_Kommentar) · bei uns über Collaboration "
                       "verknüpfen · „Unstimmigkeiten anzeigen“ · bei Änderungen „S&D-Modell der Architektur aktualisieren“."
                       % (e["anzahl"], e["ebenen"], e["pfad"]), GRUEN)

    def zeigen(self):
        self.f.modal()


def exportieren(uiapp, modus="aktualisieren"):
    ExportFenster(uiapp, modus).zeigen()


# ------------------------------------------------------------------ Unstimmigkeiten (freies Fenster)

class UnstimmigFenster(object):
    """Freies Fenster neben Revit. Revit-API läuft über die Warteschlange (ExternalEvent)."""

    def __init__(self, uiapp):
        self.doc = uiapp.ActiveUIDocument.Document
        self.f = f = Fenster("sd_abgleich.xaml", besitzer(uiapp))
        self.q = Warteschlange(self.fehler)
        self.zeilen, self.quellen = [], []
        f.c_filter.ItemsSource = [n for n, _ in closedbim.FILTER]
        f.c_filter.SelectedIndex = 0
        f.c_toleranz.Text = "10"
        self.ansichten = _ansicht_waehlen(f.c_ansicht, self.doc)
        f.c_ansicht.SelectionChanged += lambda s, a: self.q.auftrag("S&D-Modelle suchen", lambda u: self.quellen_laden())
        f.c_filter.SelectionChanged += lambda s, a: self.zeigen()
        f.b_neu.Click += lambda s, a: self.q.auftrag("Vergleichen", lambda u: self.vergleichen())
        f.b_laden.Click += lambda s, a: self.q.auftrag("Verknüpfung neu laden", lambda u: self.neu_laden())
        f.b_markieren.Click += lambda s, a: self.q.auftrag("In Revit markieren", self.markieren)
        f.b_uebernehmen.Click += lambda s, a: self.q.auftrag("Übernehmen", lambda u: self.uebernehmen())
        f.b_zu.Click += lambda s, a: f.schliessen()
        f.fenster.Closed += lambda s, a: System.AppDomain.CurrentDomain.SetData(SCHLUESSEL_UNSTIMMIG, None)
        self.quellen_laden()                    # im API-Kontext des Knopfs
        if self.quellen:
            self.vergleichen()

    def fehler(self, text):
        self.f.t_status.Text = text
        self.f.t_status.Foreground = ROT

    def status(self, text):
        self.f.t_status.Text = text
        self.f.t_status.Foreground = DUNKEL
        self.f.rendern()

    def ansicht(self):
        i = self.f.c_ansicht.SelectedIndex
        return self.ansichten[i] if 0 <= i < len(self.ansichten) else None

    def quellen_laden(self):
        a = self.ansicht()
        self.unsere = closedbim.sd_in_ansicht(self.doc, a) if a else []
        self.quellen = closedbim.sd_quellen(self.doc, self.unsere) if a else []
        self.f.c_modell.ItemsSource = ["%s – %d Durchbrüche, %d aus diesem Modell" % (b, n, t) for b, _, _, n, t in self.quellen]
        self.f.c_modell.SelectedIndex = 0 if self.quellen else -1
        if a is None:
            self.status("Bitte die 3D-Ansicht wählen, in der unsere Durchbrüche sichtbar sind.")
        elif not self.quellen:
            self.status("Kein S&D-Modell gefunden – verknüpfen (z. B. über Collaboration) oder in Revit öffnen, dann "
                        "3D-Ansicht erneut wählen.")

    def toleranz(self):
        try:
            return max(0.0, float((self.f.c_toleranz.Text or "10").replace(",", ".")))
        except ValueError:
            return 10.0

    def neu_laden(self):
        """Verknüpftes S&D-Modell neu laden (letzter synchronisierter Stand), dann neu vergleichen."""
        from Autodesk.Revit import DB
        i = self.f.c_modell.SelectedIndex
        if not (0 <= i < len(self.quellen)):
            self.fehler("Bitte ein S&D-Modell wählen.")
            return
        bezeichnung, ld, geoeffnet = self.quellen[i][0], self.quellen[i][1], self.quellen[i][2]
        if geoeffnet:
            self.status("„%s“ ist in Revit geöffnet – das ist schon der aktuelle Stand (neuester Stand: Modell schließen "
                        "und aus ACC neu öffnen)." % ld.Title)
            return
        titel = ld.Title
        self.status("„%s“ wird neu geladen …" % titel)
        for li in DB.FilteredElementCollector(self.doc).OfClass(DB.RevitLinkInstance):
            d = li.GetLinkDocument()
            if d is not None and d.Equals(ld):
                self.doc.GetElement(li.GetTypeId()).Reload()
                break
        self.quellen_laden()
        namen = [q[1].Title for q in self.quellen]
        if titel in namen:
            self.f.c_modell.SelectedIndex = namen.index(titel)
        self.vergleichen()
        self.status("„%s“ neu geladen und verglichen." % titel)

    def vergleichen(self):
        i = self.f.c_modell.SelectedIndex
        if not (0 <= i < len(self.quellen)):
            self.fehler("Bitte ein S&D-Modell wählen.")
            return
        self.status("Vergleichen …")
        self.zeilen = closedbim.abgleichen(self.doc, self.quellen[i][1], self.unsere, self.toleranz())
        self.f.fenster.Title = "Unstimmigkeiten – %s" % self.quellen[i][1].Title
        self.zeigen()
        self.status("Verglichen mit „%s“." % self.quellen[i][1].Title)

    def zeigen(self):
        f = closedbim.FILTER[max(0, self.f.c_filter.SelectedIndex)][1]
        sichtbar = [z for z in self.zeilen if f(z)]
        self.f.l_liste.ItemsSource = sichtbar
        z = self.zeilen
        n = lambda f: sum(1 for x in z if f(x))
        self.f.t_zahlen.Text = (
            "%d Durchbrüche · %d synchron · %d mit Neuem von der Architektur · %d Lage/Größe/Typ abweichend · %d fehlen "
            "im S&D-Modell · %d nur im S&D-Modell   |   Architektur: %d frei · %d nicht frei · %d ungeprüft   –   %d angezeigt"
            % (len(z), n(lambda x: x.synchron), n(lambda x: x.neu_von_arc),
               n(lambda x: x.unser is not None and x.arc is not None and not x.geometrie_ok),
               n(lambda x: x.arc is None), n(lambda x: x.unser is None),
               n(lambda x: x.freigabe_arc is True), n(lambda x: x.freigabe_arc is False),
               n(lambda x: x.arc is not None and x.freigabe_arc is None), len(sichtbar)))

    def markieren(self, uiapp):
        from System.Collections.Generic import List
        from Autodesk.Revit import DB
        ids = [x.unser.Id for x in self.f.l_liste.SelectedItems if x.unser is not None]
        if not ids:
            self.fehler("Bitte Zeilen wählen, die es bei uns gibt.")
            return
        uidoc = uiapp.ActiveUIDocument
        if not uidoc.Document.Equals(self.doc):
            self.fehler("Bitte erst wieder in „%s“ wechseln." % self.doc.Title)
            return
        uidoc.Selection.SetElementIds(List[DB.ElementId](ids))
        uidoc.ShowElements(List[DB.ElementId](ids))
        self.status("%d Durchbrüche in Revit markiert." % len(ids))

    def uebernehmen(self):
        auswahl = list(self.f.l_liste.SelectedItems) or self.zeilen     # nichts gewählt: alle Durchbrüche
        self.status("Übernehmen …")
        g, u, s = closedbim.uebernehmen(self.doc, auswahl, bool(self.f.c_status.IsChecked),
                                        bool(self.f.c_kommentar.IsChecked), bool(self.f.c_synchron.IsChecked))
        self.zeigen()
        self.status("%d Durchbrüche aktualisiert, %d ohne Änderung%s." % (
            g, u, (", %d gesperrt (gehören gerade einem anderen Bearbeiter)" % s) if s else ""))


def unstimmigkeiten(uiapp):
    alt = System.AppDomain.CurrentDomain.GetData(SCHLUESSEL_UNSTIMMIG)
    if alt is not None:
        try:
            alt.f.zeigen()
            return alt
        except Exception:
            pass
    neu = UnstimmigFenster(uiapp)
    System.AppDomain.CurrentDomain.SetData(SCHLUESSEL_UNSTIMMIG, neu)
    neu.f.zeigen()
    return neu


# ------------------------------------------------------------------ Ablauf

def stand(doc):
    """Texte für den Dialog: 3D-Ansicht, S&D-Modelle, Sicherungsordner."""
    m = closedbim._merker(doc)
    ansicht = next((v for v in closedbim.ansichten_3d(doc) if v.Name == m.get("ansicht")), None)
    sicherung = m.get("sicherung_ordner") or "noch keiner – beim ersten Aktualisieren wählen"
    if ansicht is None:
        return {"ansicht": "noch keine – beim ersten Export wählen", "modelle": "–", "sicherung": sicherung}
    unsere = closedbim.sd_in_ansicht(doc, ansicht)
    quellen = closedbim.sd_quellen(doc, unsere)
    modelle = "\n".join("%s – %d Durchbrüche, %d aus diesem Modell" % (b, n, t) for b, _, _, n, t in quellen) or \
        "keins gefunden – S&D-Modell verknüpfen (Collaboration) oder öffnen"
    return {"ansicht": "%s (%d Durchbrüche)" % (ansicht.Name, len(unsere)), "modelle": modelle, "sicherung": sicherung}


def ablauf(uiapp):
    doc = uiapp.ActiveUIDocument.Document
    f = Fenster("closedbim_ablauf.xaml", besitzer(uiapp))
    danach = []

    def stand_zeigen():
        s = stand(doc)
        f.t_ansicht.Text, f.t_modelle.Text, f.t_sicherung.Text = s["ansicht"], s["modelle"], s["sicherung"]

    def export(modus):
        ExportFenster(uiapp, modus).zeigen()
        stand_zeigen()

    def sicherung():
        o = ordner_waehlen("Ordner für die Sicherungen der S&D-Modelle", closedbim._merker(doc).get("sicherung_ordner"))
        if o:
            closedbim._merker(doc, {"sicherung_ordner": o})
            stand_zeigen()

    def unstimmig():
        danach.append(True)
        f.schliessen()

    f.b_neu.Click += lambda s, a: export("neu")
    f.b_aktualisieren.Click += lambda s, a: export("aktualisieren")
    f.b_unstimmig.Click += lambda s, a: unstimmig()
    f.b_sicherung.Click += lambda s, a: sicherung()
    f.b_zu.Click += lambda s, a: f.schliessen()
    stand_zeigen()
    f.modal()
    if danach:
        unstimmigkeiten(uiapp)
