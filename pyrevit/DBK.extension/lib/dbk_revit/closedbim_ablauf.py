# -*- coding: utf-8 -*-
"""Closed BIM – Bedienung in eigenen Fenstern (keine pyRevit-Dialoge).

  Ablauf                    Übersicht mit den drei Wegen und dem Stand; startet die anderen Fenster
  S&D aktualisieren         Vorschau sofort → Sicherung → nur die Abweichungen ins geöffnete S&D-Modell
                            (aus dem Ablauf auch: neues S&D-Modell erstellen)
  Unstimmigkeiten           freies Fenster neben Revit: Liste, Filter, „In Revit markieren“ (Fenster bleibt offen),
                            Freigaben und Kommentare übernehmen, Prüfbericht als PDF

Erklärungen stehen in der Anleitung („?“), nicht in den Fenstern. Jedes Fenster legt beim Benutzen ein Bild von sich
für die Anleitung ab (nur lokal).
"""
from __future__ import unicode_literals

import os
import time
import traceback

import clr
clr.AddReference("PresentationFramework")     # WPF zuerst laden – im frischen Knopf-Lauf ist es noch nicht da
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
import System
from System.Windows import Thickness, Visibility, FontWeights
from System.Windows.Controls import Border, StackPanel, TextBlock
from System.Windows.Media import SolidColorBrush, Color

from . import anleitung, closedbim
from .fenster import Fenster, Warteschlange, besitzer, datei_oeffnen, datei_speichern, meldung, ordner_waehlen

SCHLUESSEL_UNSTIMMIG = "DBK_Unstimmigkeiten_Fenster"


def _farbe(r, g, b):
    return SolidColorBrush(Color.FromRgb(r, g, b))


ROT, DUNKEL, GRUEN = _farbe(163, 45, 45), _farbe(63, 63, 70), _farbe(59, 109, 17)
BLAU, GRAU, GRAU_HELL = _farbe(24, 95, 165), _farbe(113, 113, 122), _farbe(161, 161, 170)
WEISS, LINIE = _farbe(255, 255, 255), _farbe(228, 228, 231)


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


def _info(f):
    """„?“: Anleitung mit aktuellen Bildern bauen und öffnen."""
    def klick(s, a):
        try:
            anleitung.oeffnen()
        except Exception as e:
            print(traceback.format_exc())
            meldung("Anleitung", "Die Anleitung ließ sich nicht erstellen:\n%s" % e, f.fenster)
    f.b_info.Click += klick


def _bild_bei_anzeige(f, name):
    """Beim ersten Anzeigen ein Bild für die Anleitung ablegen."""
    f.fenster.ContentRendered += lambda s, a: anleitung.aufnehmen(f.fenster, name)


def _bild(f, name):
    """Bild jetzt ablegen (nur, wenn das Fenster schon sichtbar ist)."""
    if f.fenster.IsLoaded:
        f.rendern()
        anleitung.aufnehmen(f.fenster, name)


# ------------------------------------------------------------------ S&D aktualisieren / neues S&D-Modell

STANDARD_SICHERUNG = os.path.join(os.path.expanduser("~"), "Documents", "DBK-Sicherungen")


class ExportFenster(object):
    """„S&D aktualisieren“ (Normalfall, Vorschau sofort) bzw. – nur aus dem Ablauf – eine neue Revit-Datei erstellen."""

    def __init__(self, uiapp, modus="aktualisieren"):
        self.uiapp = uiapp
        self.doc = uiapp.ActiveUIDocument.Document
        self.f = f = Fenster("sd_export.xaml", besitzer(uiapp))
        self.neu = modus == "neu"
        self.bildname = "export_neu" if self.neu else "export_aktualisieren"
        self.plan, self.quellen, self.alle_quellen = None, [], []
        self.ansichten = _ansicht_waehlen(f.c_ansicht, self.doc)
        m = closedbim._merker(self.doc)
        self.sicherung = m.get("sicherung_ordner") or STANDARD_SICHERUNG
        f.t_sicherung.Text = self.sicherung
        f.t_sicherung.ToolTip = self.sicherung
        name = "%s_SD.rvt" % "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.doc.Title).strip()
        f.e_pfad.Text = os.path.join(os.path.dirname(m["datei"]) if m.get("datei") else
                                     os.path.join(os.path.expanduser("~"), "Documents"), name)
        if self.neu:
            f.fenster.Title = f.t_titel.Text = "Neues S&D-Modell erstellen"
            f.b_los.Content = "Erstellen"
        for el in (f.l_modell, f.c_modell, f.l_sicherung, f.t_sicherung, f.b_sicherung, f.b_vorschau):
            _sichtbar(el, not self.neu)
        for el in (f.l_pfad, f.e_pfad, f.b_pfad):
            _sichtbar(el, self.neu)
        if f.c_ansicht.SelectedIndex < 0:       # noch keine Ansicht gemerkt: Auswahl gleich zeigen
            self._ansicht_aendern()
        f.c_ansicht.SelectionChanged += lambda s, a: self.ansicht_gewechselt()
        f.c_modell.SelectionChanged += lambda s, a: self.vorschau()
        f.b_ansicht.Click += lambda s, a: self._ansicht_aendern()
        f.b_sicherung.Click += lambda s, a: self._ordner()
        f.b_pfad.Click += lambda s, a: self._pfad()
        f.b_vorschau.Click += lambda s, a: self.vorschau()
        f.b_los.Click += lambda s, a: self.los()
        f.b_zu.Click += lambda s, a: f.schliessen()
        _info(f)
        _bild_bei_anzeige(f, self.bildname)
        self.ansicht_gewechselt()

    # -- Zustand

    def ansicht(self):
        i = self.f.c_ansicht.SelectedIndex
        return self.ansichten[i] if 0 <= i < len(self.ansichten) else None

    def quelle(self):
        i = self.f.c_modell.SelectedIndex
        return self.quellen[i] if 0 <= i < len(self.quellen) else None

    def _ansicht_aendern(self):
        _sichtbar(self.f.t_ansicht, False)
        _sichtbar(self.f.b_ansicht, False)
        _sichtbar(self.f.c_ansicht, True)

    def ansicht_gewechselt(self):
        f, a = self.f, self.ansicht()
        self.plan = None
        unsere = closedbim.sd_in_ansicht(self.doc, a) if a else []
        weitere = len(closedbim.weitere_in_ansicht(self.doc, a)) if a and self.neu else 0
        f.t_ansicht.Text = ("%s  ·  %d Durchbrüche%s" % (a.Name, len(unsere), ("  ·  %d weitere Elemente" % weitere)
                                                          if weitere else "")) if a else "–"
        self.quellen = closedbim.sd_quellen(self.doc, unsere, nur_geoeffnet=True) if a else []
        self.alle_quellen = [q for q in closedbim.sd_quellen(self.doc, unsere) if q[4]] if a else []
        f.c_modell.ItemsSource = [closedbim.quelle_text(q).replace("  (geöffnet)", "") for q in self.quellen]
        hinweis = ""
        if a is None:
            hinweis = "Bitte die 3D-Ansicht wählen."
        elif not self.neu and not any(q[3] for q in self.quellen):
            hinweis = "Kein S&D-Modell geöffnet – erst aus ACC öffnen, dann dieses Fenster neu öffnen."
        elif self.neu and self.alle_quellen:
            hinweis = ("Es gibt schon ein S&D-Modell (%s). Eine neue Datei verliert die Prüfung der Architektur."
                       % self.alle_quellen[0][0])
        f.t_hinweis.Text = hinweis
        _sichtbar(f.t_hinweis, bool(hinweis))
        if self.neu:
            self._ergebnis("Bereit", "")
            f.b_los.IsEnabled = a is not None
        elif self.quellen:
            f.c_modell.SelectedIndex = 0        # löst die Vorschau aus
            if self.plan is None:
                self.vorschau()
        else:
            self._ergebnis("Vorschau", "")
            f.b_los.IsEnabled = False

    # -- Eingaben

    def _ordner(self):
        o = ordner_waehlen("Ordner für die Sicherungen der S&D-Modelle", self.sicherung)
        if o:
            self.sicherung = o
            self.f.t_sicherung.Text = self.f.t_sicherung.ToolTip = o
            closedbim._merker(self.doc, {"sicherung_ordner": o})

    def _pfad(self):
        p = datei_speichern("S&D-Modell speichern unter", os.path.basename(self.f.e_pfad.Text),
                            os.path.dirname(self.f.e_pfad.Text))
        if p:
            self.f.e_pfad.Text = p

    # -- Anzeige

    def _lauf(self, text):
        """Kurzer Vorgang ohne Schritte (Vergleichen)."""
        self._schritte = [text] if text else []
        self._schritt(0 if text else None)

    def _start(self, schritte):
        """Fortschritt mit Schrittliste anzeigen; danach self._schritt(i) je Schritt aufrufen."""
        self._schritte = list(schritte)
        self._schritt(0)
        return self._schritt

    def _schritt(self, i):
        """Schritt i beginnt (i = Anzahl: fertig, None: Anzeige ausblenden)."""
        f, schritte = self.f, self._schritte
        aktiv = i is not None and bool(schritte)
        _sichtbar(f.k_lauf, aktiv)
        for b in (f.b_vorschau, f.b_los, f.b_zu):
            b.IsEnabled = not aktiv
        if aktiv:
            n = len(schritte)
            fertig = min(i, n)
            f.t_status.Text = ("Schritt %d von %d: %s" % (i + 1, n, schritte[i])) if i < n else "Fertig"
            f.t_prozent.Text = "%d %%" % int(round(100.0 * fertig / n))
            breite = f.p_balken.Parent.ActualWidth or 640
            f.p_balken.Width = breite * fertig / float(n)
            f.s_schritte.Children.Clear()
            if n > 1:
                for k, s in enumerate(schritte):
                    t = TextBlock()
                    t.Text = u"%s  %s" % (u"✓" if k < i else (u"●" if k == i else u"○"), s)
                    t.Margin = Thickness(0, 1, 0, 1)
                    t.Foreground = GRUEN if k < i else (BLAU if k == i else GRAU_HELL)
                    if k == i:
                        t.FontWeight = FontWeights.SemiBold
                    f.s_schritte.Children.Add(t)
        f.rendern()

    def _ergebnis(self, titel, text, farbe=None, kacheln=None):
        """Titel, Kennzahlen als Kacheln [(Zahl, Bezeichnung)] und kurze Zusatzzeilen."""
        f = self.f
        f.t_vorschau_titel.Text = titel
        f.t_vorschau_titel.Foreground = farbe or _farbe(24, 24, 27)
        f.t_vorschau.Text = text or ""
        f.t_vorschau.Foreground = ROT if farbe is ROT else GRAU
        _sichtbar(f.t_vorschau, bool(text))
        f.g_zahlen.Children.Clear()
        for zahl, name in kacheln or []:
            k = Border()
            k.Background, k.BorderBrush = WEISS, LINIE
            k.BorderThickness = Thickness(1)
            k.CornerRadius = System.Windows.CornerRadius(6)
            k.Padding = Thickness(10, 7, 10, 7)
            k.Margin = Thickness(0, 0, 8, 0)
            sp = StackPanel()
            z = TextBlock()
            z.Text = "%d" % zahl
            z.FontSize = 20
            z.FontWeight = FontWeights.SemiBold
            z.Foreground = (BLAU if zahl else GRAU_HELL)
            n = TextBlock()
            n.Text = name
            n.Foreground = GRAU
            n.FontSize = 11.5
            sp.Children.Add(z)
            sp.Children.Add(n)
            k.Child = sp
            f.g_zahlen.Children.Add(k)
        _sichtbar(f.g_zahlen, bool(kacheln))

    def _fehler(self, e):
        print(traceback.format_exc())
        self._ergebnis("Fehler", unicode(e), ROT)

    # -- Ablauf

    def vorschau(self):
        if self.neu:
            return
        q, ansicht = self.quelle(), self.ansicht()
        if q is None or ansicht is None:
            self._ergebnis("Vorschau", "Bitte 3D-Ansicht und geöffnetes S&D-Modell wählen.", ROT)
            self.f.b_los.IsEnabled = False
            return
        if not q[3]:
            self.plan = None
            self._ergebnis("Kein S&D-Modell", "„%s“ enthält keine Durchbrüche mit DBK-Kennung." % q[1].Title, ROT)
            self.f.b_los.IsEnabled = False
            return
        try:
            self._lauf("Vergleichen …")
            self.plan = closedbim.planen(self.doc, q[1], ansicht)
        except Exception as e:
            self._fehler(e)
            return
        finally:
            self._lauf(None)
        if self.plan["nichts"]:
            self._ergebnis("Alles aktuell", "", GRUEN, closedbim.plan_kacheln(self.plan))
            self.f.b_los.IsEnabled = False
        else:
            self._ergebnis("Vorschau – noch nichts geändert", closedbim.plan_details(self.plan), None,
                           closedbim.plan_kacheln(self.plan))
            self.f.b_los.IsEnabled = True
        _bild(self.f, self.bildname)

    def los(self):
        if self.neu:
            self._neu()
        else:
            self._aktualisieren()

    def _aktualisieren(self):
        if self.plan is None:
            self.vorschau()
            return
        basis = self.sicherung                  # Standard: Dokumente\DBK-Sicherungen (wird bei Bedarf angelegt)
        if not os.path.isdir(basis):
            os.makedirs(basis)
        try:
            e = closedbim.ausfuehren(self.doc, self.plan, basis, self._start(closedbim.SCHRITTE_AKTUALISIEREN))
        except Exception as ex:
            self._fehler(ex)
            return
        finally:
            self._schritt(None)
        g = e["gesperrt"]
        zeilen = ["Sicherung: %s" % e["sicherung"]]
        if e["w_geaendert"] or e["w_neu"] or e["w_entfaellt"] or e["w_geloescht"]:
            zeilen.append("Weitere Elemente: %d ersetzt · %d neu · %d entfällt · %d gelöscht" % (
                e["w_geaendert"], e["w_neu"], e["w_entfaellt"], e["w_geloescht"]))
        if e["geloescht"]:
            zeilen.append("Gelöscht (waren schon „Entfällt“): %d" % e["geloescht"])
        if e["nachgezogen"]:
            zeilen.append("Werte nachgetragen bzw. Hinweise geleert: %d" % e["nachgezogen"])
        if e["gesperrt_uns"]:
            zeilen.append("Bei uns gesperrt, nicht übernommen: %d" % e["gesperrt_uns"])
        if g:
            zeilen.append("Ausgelassen (in Bearbeitung): " + ", ".join(
                "%s (%s)" % (n, b) for n, b in sorted(g.items())[:10]) + (" …" if len(g) > 10 else ""))
        if e.get("nicht_kopiert"):
            zeilen.append("Nicht kopierbar: %d Elemente" % e["nicht_kopiert"])
        if e.get("alte_entfernt"):
            zeilen.append("Alte Parameter entfernt: %s" % ", ".join(e["alte_entfernt"]))
        zeilen.append("Passt etwas nicht: S&D-Modell ohne Speichern schließen.")
        self._ergebnis("Erledigt – jetzt „%s“ synchronisieren" % self.plan["ziel"].Title, "\n".join(zeilen), GRUEN,
                       [(e["uebernommen"], "zu uns"), (e["geaendert"], "ersetzt"), (e["neu"], "neu"),
                        (e["entfaellt"], "entfällt"), (e["unveraendert"], "unverändert")])
        self.plan = None
        self.f.b_los.IsEnabled = False

    def _neu(self):
        ansicht, pfad = self.ansicht(), self.f.e_pfad.Text.strip()
        if ansicht is None or not pfad.lower().endswith(".rvt"):
            self._ergebnis("Angaben fehlen", "Bitte 3D-Ansicht und Speicherort (….rvt) angeben.", ROT)
            return
        try:
            e = closedbim.exportieren(self.doc, ansicht, pfad, self._start(closedbim.SCHRITTE_NEU))
        except Exception as ex:
            self._fehler(ex)
            return
        finally:
            self._schritt(None)
        self._ergebnis("Erstellt", "%s\nNächster Schritt: in ACC ablegen und bei uns über Collaboration verknüpfen.%s"
                       % (e["pfad"], ("\nNicht kopierbar: %d Elemente" % e["nicht_kopiert"]) if e["nicht_kopiert"]
                          else ""), GRUEN,
                       [(e["anzahl"], "Durchbrüche"), (e["weitere"], "weitere Elemente"), (e["ebenen"], "Ebenen")])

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
        self.zeilen, self.quellen, self.verglichen = [], [], None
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
        f.b_bericht.Click += lambda s, a: self.q.auftrag("Bericht", lambda u: self.bericht())
        f.b_zu.Click += lambda s, a: f.schliessen()
        f.fenster.Closed += lambda s, a: System.AppDomain.CurrentDomain.SetData(SCHLUESSEL_UNSTIMMIG, None)
        _info(f)
        _bild_bei_anzeige(f, "unstimmigkeiten")
        self.quellen_laden()                    # im API-Kontext des Knopfs
        if self.quellen and self.quellen[0][3]:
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

    def quelle(self):
        i = self.f.c_modell.SelectedIndex
        return self.quellen[i] if 0 <= i < len(self.quellen) else None

    def quellen_laden(self):
        a = self.ansicht()
        self.unsere = closedbim.sd_in_ansicht(self.doc, a) if a else []
        self.quellen = closedbim.sd_quellen(self.doc, self.unsere) if a else []
        self.f.c_modell.ItemsSource = [closedbim.quelle_text(q) for q in self.quellen]
        self.f.c_modell.SelectedIndex = 0 if self.quellen else -1
        if a is None:
            self.status("Bitte die 3D-Ansicht wählen.")
        elif not self.quellen:
            self.status("Keine Verknüpfung geladen und kein weiteres Modell geöffnet.")

    def toleranz(self):
        try:
            return max(0.0, float((self.f.c_toleranz.Text or "10").replace(",", ".")))
        except ValueError:
            return 10.0

    def neu_laden(self):
        """Verknüpftes Modell neu laden (letzter synchronisierter Stand), dann neu vergleichen."""
        from Autodesk.Revit import DB
        q = self.quelle()
        if q is None:
            self.fehler("Bitte ein Modell wählen.")
            return
        if q[2]:
            self.status("„%s“ ist geöffnet – das ist schon der aktuelle Stand." % q[1].Title)
            return
        titel = q[1].Title
        self.status("„%s“ wird neu geladen …" % titel)
        for li in DB.FilteredElementCollector(self.doc).OfClass(DB.RevitLinkInstance):
            d = li.GetLinkDocument()
            if d is not None and d.Equals(q[1]):
                self.doc.GetElement(li.GetTypeId()).Reload()
                break
        self.quellen_laden()
        namen = [x[1].Title for x in self.quellen]
        if titel in namen:
            self.f.c_modell.SelectedIndex = namen.index(titel)
        self.vergleichen()
        self.status("„%s“ neu geladen und verglichen." % titel)

    def vergleichen(self):
        q = self.quelle()
        if q is None:
            self.fehler("Bitte ein Modell wählen.")
            return
        self.status("Vergleichen …")
        self.zeilen = closedbim.abgleichen(self.doc, q[1], self.unsere, self.toleranz())
        self.verglichen = q[1]
        self.f.fenster.Title = "Unstimmigkeiten – %s" % q[1].Title
        self.zeigen()
        fehlen = closedbim.parameter_fehlen(self.doc)
        self.status(("Verglichen mit „%s“." % q[1].Title) + (
            "  Fehlende Parameter (%s) legt „Übernehmen“ an." % ", ".join(fehlen) if fehlen else "") + (
            "" if q[3] else "  Hinweis: kein S&D-Modell – Zuordnung nur über die Lage."))
        _bild(self.f, "unstimmigkeiten")

    def zeigen(self):
        f = closedbim.FILTER[max(0, self.f.c_filter.SelectedIndex)][1]
        sichtbar = [z for z in self.zeilen if f(z)]
        self.f.l_liste.ItemsSource = sichtbar
        z = self.zeilen
        n = lambda f: sum(1 for x in z if f(x))
        self.f.t_zahlen.Text = (
            "%d Durchbrüche  ·  %d synchron  ·  %d neu von der Architektur  ·  %d abweichend  ·  "
            "Architektur: %d frei, %d nicht frei, %d offen  ·  %d angezeigt"
            % (len(z), n(lambda x: x.synchron), n(lambda x: x.neu_von_arc), n(lambda x: not x.geometrie_ok),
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
        fehlten = closedbim.parameter_fehlen(self.doc)
        g, u, s = closedbim.uebernehmen(self.doc, auswahl, bool(self.f.c_status.IsChecked),
                                        bool(self.f.c_kommentar.IsChecked), bool(self.f.c_synchron.IsChecked))
        self.zeigen()
        self.status("%s%d übernommen, %d ohne Änderung%s – danach unser Modell synchronisieren." % (
            ("Angelegt: %s. " % ", ".join(fehlten)) if fehlten else "", g, u,
            (", %d gesperrt (in Bearbeitung)" % s) if s else ""))

    def bericht(self):
        if not self.zeilen or self.verglichen is None:
            self.fehler("Erst vergleichen.")
            return
        from . import bericht
        m = closedbim._merker(self.doc)
        ordner = m.get("sicherung_ordner") or STANDARD_SICHERUNG
        if not os.path.isdir(ordner):
            os.makedirs(ordner)
        titel = self.verglichen.Title
        vorschlag = "Prüfbericht %s %s.pdf" % ("".join(c if c.isalnum() or c in "-_ " else "_" for c in titel).strip(),
                                               time.strftime("%Y-%m-%d"))
        pfad = datei_speichern("Prüfbericht speichern unter", vorschlag, ordner, "PDF (*.pdf)|*.pdf")
        if not pfad:
            return
        self.status("Bericht wird erstellt …")
        try:
            bericht.erstellen(self.zeilen, pfad, self.doc.Title, titel)
        except Exception as ex:                 # meist: Datei ist gerade im PDF-Betrachter offen
            print(traceback.format_exc())
            self.fehler("Bericht nicht gespeichert (%s) – ist „%s“ gerade geöffnet?" % (ex, os.path.basename(pfad)))
            return
        self.status("Bericht gespeichert: %s" % pfad)
        datei_oeffnen(pfad)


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
    sicherung = m.get("sicherung_ordner") or STANDARD_SICHERUNG
    if ansicht is None:
        return {"ansicht": "noch keine", "modelle": "–", "sicherung": sicherung}
    unsere = closedbim.sd_in_ansicht(doc, ansicht)
    quellen = [q for q in closedbim.sd_quellen(doc, unsere) if q[3]]
    modelle = "\n".join(closedbim.quelle_text(q) for q in quellen) or "keins verknüpft oder geöffnet"
    return {"ansicht": "%s  ·  %d Durchbrüche" % (ansicht.Name, len(unsere)), "modelle": modelle, "sicherung": sicherung}


def ablauf(uiapp):
    doc = uiapp.ActiveUIDocument.Document
    f = Fenster("closedbim_ablauf.xaml", besitzer(uiapp))
    danach = []

    def stand_zeigen():
        s = stand(doc)
        f.t_ansicht.Text, f.t_modelle.Text, f.t_sicherung.Text = s["ansicht"], s["modelle"], s["sicherung"]
        f.t_sicherung.ToolTip = s["sicherung"]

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
    _info(f)
    _bild_bei_anzeige(f, "ablauf")
    stand_zeigen()
    f.modal()
    if danach:
        unstimmigkeiten(uiapp)
