# -*- coding: utf-8 -*-
"""Durchbruchsprüfung in Revit – eigenes Fenster neben Revit (auch auf dem zweiten Bildschirm).

Gleicher Inhalt wie rechts im Viewer: Suche, Filter, Liste, Detail mit Freigeben/Ablehnen und
Verlauf als Chat. Schreibt dieselben Ereignisse in denselben Projektordner – eine Freigabe hier
erscheint im Viewer (und umgekehrt), sobald der Ordner abgeglichen ist. Neue Einträge anderer
werden alle 5 Sekunden im Hintergrund gelesen.

Mit Revit verbunden: Wer in Revit einen Durchbruch wählt – im eigenen Modell oder in einer
Verknüpfung (Tab), z. B. dem über ACC/Collaboration geteilten TGA-Modell –, sieht ihn hier sofort;
ein Klick in der Liste markiert ihn in Revit. Gefunden wird über die UniqueId; der Abgleich der
Lage zeigt, ob das Element im Modell noch so ist wie eingereicht.

Was die Revit-API braucht (Zeigen, Projekt lesen, Lage prüfen), läuft über ein ExternalEvent.
"""
from __future__ import unicode_literals

import os
import time
import traceback

import System
from System import Action, TimeSpan
from System.Threading import Thread, ThreadStart
from System.Windows import Thickness, TextWrapping, FontWeights, Visibility, HorizontalAlignment, CornerRadius
from System.Windows.Controls import StackPanel, TextBlock, Orientation, ListBoxItem, Border
from System.Windows.Input import Key, ModifierKeys, Keyboard
from System.Windows.Media import SolidColorBrush, ColorConverter
from System.Windows.Threading import DispatcherTimer
from Autodesk.Revit import DB, UI
from pyrevit import forms, HOST_APP

from dbk_core import Ablage, Projekt, berechne
from . import ansichten, einstellungen

XAML = os.path.join(os.path.dirname(__file__), "ui", "pruefleiste.xaml")
SCHLUESSEL = "DBK_Pruefung_Fenster"     # AppDomain: das eine offene Fenster (überlebt pyRevit-Neuladen)
MAX_ZEILEN = 400
NACHLADEN_S = 5

STATUS_FILTER = [("", "Alle Status"), ("offen", "In Prüfung"), ("blockiert", "Abgelehnt"), ("freigabe", "Freigegeben")]


def _pinsel(farbe):
    b = SolidColorBrush(ColorConverter.ConvertFromString(farbe))
    b.Freeze()
    return b


FARBE = {"offen": _pinsel("#854F0B"), "blockiert": _pinsel("#A32D2D"), "freigabe": _pinsel("#3B6D11")}
PILL = {"offen": _pinsel("#EF9F27"), "blockiert": _pinsel("#E24B4A"), "freigabe": _pinsel("#639922"), "entfaellt": _pinsel("#a1a1aa")}
GRAU, TEXT, ORANGE = _pinsel("#71717a"), _pinsel("#18181b"), _pinsel("#854F0B")
BLASE_EIGEN, BLASE_ANDERE, LINIE = _pinsel("#e6f0fa"), _pinsel("#f4f4f5"), _pinsel("#e4e4e7")
LAGE_OK, LAGE_WARN, LAGE_FEHLT = _pinsel("#eef6e6"), _pinsel("#fcebd2"), _pinsel("#f8d9d9")


def masse_text(od):
    """Wie im Viewer: „Decke B × L 335 × 270 mm · Tiefe 300 · UK −0,18 m · OK +0,12 m“."""
    m = (od.get("geometrie") or {}).get("masse") or {}

    def mm(v):
        return "{:,}".format(int(round(v))).replace(",", ".")

    def meter(v):
        return ("+" if v >= 0 else "−") + ("%.2f m" % (abs(v) / 1000.0)).replace(".", ",")
    if m.get("durchmesser"):
        teil = "Ø %s mm" % mm(m["durchmesser"])
    elif m.get("laenge"):
        teil = "B × L %s × %s mm" % (mm(m.get("breite", 0)), mm(m["laenge"]))
    elif m.get("breite"):
        teil = "B × H %s × %s mm" % (mm(m["breite"]), mm(m.get("hoehe", 0)))
    else:
        teil = od.get("groesse") or ""
    art = {"decke": "Decke", "wand": "Wand"}.get(od.get("lage"), "")
    teile = [(" ".join(x for x in (art, teil) if x))]
    if m.get("tiefe"):
        teile.append("Tiefe %s" % mm(m["tiefe"]))
    if od.get("uk_mm") is not None:
        teile.append("UK " + meter(od["uk_mm"]))
    if od.get("ok_mm") is not None:
        teile.append("OK " + meter(od["ok_mm"]))
    return " · ".join(t for t in teile if t)


def wirt_text(od):
    w = od.get("wirt") or {}
    k = {"Wände": "Wand", "Geschossdecken": "Decke", "Dächer": "Dach"}.get(w.get("kategorie"), w.get("kategorie") or "")
    if w.get("tragend"):
        k += " tragend"
    elif w.get("tragend") is False:
        k += " nicht tragend"
    return k


def _zeit(iso):
    try:
        return "%s.%s. %s" % (iso[8:10], iso[5:7], iso[11:16])
    except Exception:
        return iso or ""


def _datum(iso):
    return "%s.%s.%s" % (iso[8:10], iso[5:7], iso[0:4]) if iso else ""


class _Warteschlange(UI.IExternalEventHandler):
    def __init__(self, fenster):
        self.fenster = fenster
        self.auftraege = []

    def Execute(self, uiapp):
        while self.auftraege:
            titel, f = self.auftraege.pop(0)
            try:
                f(uiapp)
            except Exception as e:
                self.fenster.melden("Fehler bei „%s“: %s" % (titel, e), fehler=True)
                print(traceback.format_exc())

    def GetName(self):
        return "DBK Durchbruchsprüfung"


class PruefFenster(forms.WPFWindow):

    def __init__(self, doc):
        forms.WPFWindow.__init__(self, XAML)
        self.einst = {}
        self.dok_schluessel = None
        self.ablage = None
        self.projekt = None
        self.zustand = None
        self.auswahl = None
        self.mehrfach = []          # Sammelauswahl (Strg/Umschalt in der Liste oder in Revit)
        self.nach_uid = {}          # Revit-UniqueId -> Objekt-ID
        self.lage = {}              # Objekt-ID -> Ergebnis von ansichten.lage_pruefen
        self._laedt = False
        self._sperre = False
        self._handler = _Warteschlange(self)
        self._ereignis = UI.ExternalEvent.Create(self._handler)
        self.l_status.ItemsSource = [t for _, t in STATUS_FILTER]
        self.l_status.SelectedIndex = 0
        self.l_stand.ItemsSource = ["Alle Stände"]
        self.l_stand.SelectedIndex = 0
        self.l_suche.TextChanged += lambda s, a: self.liste_zeichnen()
        self.l_status.SelectionChanged += lambda s, a: self.liste_zeichnen()
        self.l_stand.SelectionChanged += lambda s, a: self.liste_zeichnen()
        self.l_ich.Click += lambda s, a: self.liste_zeichnen()
        self.l_liste.SelectionChanged += lambda s, a: self._gewaehlt()
        self.l_neu.Click += lambda s, a: self.auftrag("Neu laden", lambda uiapp: self.dokument(uiapp.ActiveUIDocument.Document, True))
        self.d_3d.Click += lambda s, a: self._zeigen("3d")
        self.d_2d.Click += lambda s, a: self._zeigen("2d")
        self.d_markieren.Click += lambda s, a: self._zeigen("markieren")
        self.d_frei.Click += lambda s, a: self._entscheiden("freigegeben")
        self.d_ab.Click += lambda s, a: self._entscheiden("abgelehnt")
        self.d_senden.Click += lambda s, a: self._nachricht()
        self.d_weitere.SelectionChanged += lambda s, a: self._weitere()
        self.d_text.PreviewKeyDown += self._taste
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromSeconds(NACHLADEN_S)
        self._timer.Tick += lambda s, a: self.nachladen()
        self._timer.Start()
        # Mit Revit verbunden: Auswahl und Wechsel des Modells
        self._auswahl_handler = self._revit_auswahl
        self._ansicht_handler = self._ansicht_gewechselt
        HOST_APP.uiapp.SelectionChanged += self._auswahl_handler
        HOST_APP.uiapp.ViewActivated += self._ansicht_handler
        self.Closed += self._geschlossen
        self.detail_zeichnen()
        self.dokument(doc)

    # ---------------------------------------------------------------- Grundlagen

    def auftrag(self, titel, f):
        self._handler.auftraege.append((titel, f))
        self._ereignis.Raise()

    def melden(self, text, fehler=False):
        self.l_meldung.Text = text or ""
        self.l_meldung.Foreground = FARBE["blockiert"] if fehler else GRAU

    def _im_ui(self, f):
        self.Dispatcher.BeginInvoke(Action(f))

    def _geschlossen(self, sender, args):
        self._timer.Stop()
        try:
            HOST_APP.uiapp.SelectionChanged -= self._auswahl_handler
            HOST_APP.uiapp.ViewActivated -= self._ansicht_handler
        except Exception:
            pass
        System.AppDomain.CurrentDomain.SetData(SCHLUESSEL, None)

    def _taste(self, sender, args):
        if args.Key == Key.Enter and Keyboard.Modifiers == ModifierKeys.Control:
            args.Handled = True
            self._nachricht()

    # ---------------------------------------------------------------- Projekt des aktiven Modells

    def _ansicht_gewechselt(self, sender, args):
        try:
            if args.Document is not None:
                self.dokument(args.Document)
        except Exception:
            print(traceback.format_exc())

    def dokument(self, doc, erzwingen=False):
        """Im API-Kontext aufrufen (Knopf, Ansicht gewechselt): Einstellungen des Modells lesen, laden."""
        if doc is None or doc.IsFamilyDocument:
            return
        schluessel = einstellungen.dokument_schluessel(doc)
        if schluessel == self.dok_schluessel and not erzwingen and self.ablage is not None:
            return
        self.dok_schluessel = schluessel
        self.einst = einstellungen.laden(doc)
        self.ablage, self.zustand, self.auswahl, self.mehrfach, self.lage = None, None, None, [], {}
        e = self.einst
        if not einstellungen.vollstaendig(e):
            self.l_projekt.Text = "Kein Projekt"
            self.l_wer.Text = einstellungen.projekt_konflikt(e) or (
                "„%s“ ist noch mit keinem Projekt verbunden – im Werkzeug Durchbruchskoordination › Projekt einrichten."
                % doc.Title)
            self.l_abgleich.Text = ""
            self.l_liste.Items.Clear()
            self.detail_zeichnen()
            return
        self.Title = "Durchbruchsprüfung – %s" % (e.get("projekt_name") or doc.Title)
        self.l_projekt.Text = "Projekt „%s“" % (e.get("projekt_name") or "?")
        self.projekt = Projekt.laden(os.path.join(e["projektordner"], "projekt.json"))
        self.l_wer.Text = "%s · %s · %s" % (e.get("name"), self._rollen_name(e.get("rolle")), e.get("firma"))
        self.ablage = Ablage(e["projektordner"], einstellungen.absender(e))
        self.nachladen(erst=True)

    def nachladen(self, erst=False):
        """Neue Ereignisse im Hintergrund lesen, dann im UI-Thread neu zeichnen."""
        if self._laedt or self.ablage is None:
            return
        if not erst and (not self.IsVisible or self.WindowState == System.Windows.WindowState.Minimized):
            return
        self._laedt = True
        ablage = self.ablage
        if erst:
            self.melden("Lade Ereignisse …")

        def lesen():
            neu, fehler = [], None
            try:
                neu = ablage.lade_neue()
            except Exception as ex:
                fehler = ex

            def fertig():
                self._laedt = False
                if ablage is not self.ablage:
                    return                      # inzwischen anderes Modell
                if fehler is not None:
                    self.melden("Lesen fehlgeschlagen: %s" % fehler, fehler=True)
                    self.l_abgleich.Text = "● Projektordner nicht erreichbar"
                    self.l_abgleich.Foreground = FARBE["blockiert"]
                    return
                self._abgleich_zeigen(ablage)
                if neu or erst or self.zustand is None:
                    self.zustand = berechne(ablage.alle(), self.projekt)
                    self.nach_uid = dict(((o.daten or {}).get("revit_unique_id"), oid)
                                         for oid, o in self.zustand.objekte.items() if (o.daten or {}).get("revit_unique_id"))
                    self.alles_zeichnen()
                if erst:
                    self.melden("%d Durchbrüche im Projekt." % len(self.zustand.objekte))
            self._im_ui(fertig)
        t = Thread(ThreadStart(lesen))
        t.IsBackground = True
        t.Start()

    def _abgleich_zeigen(self, ablage):
        """„abgeglichen hh:mm“ bzw. wie viele Einträge anderer Firmen noch nicht angekommen sind (Lücken in seq)."""
        a = ablage.abgleich()
        luecken = [f for f in a["firmen"] if f["fehlend"]]
        n = sum(len(f["fehlend"]) for f in luecken) + len(a["unvollstaendig"])
        if n:
            self.l_abgleich.Text = "● %d Einträge noch unterwegs (Synchronisierung läuft)" % n
            self.l_abgleich.Foreground = ORANGE
            self.l_abgleich.ToolTip = "\n".join("%s: Nr. %s fehlt noch" % (f["firma"], ", ".join(str(i) for i in f["fehlend"][:10]))
                                                for f in luecken) or "%d Dateien noch nicht vollständig" % len(a["unvollstaendig"])
        else:
            self.l_abgleich.Text = "● abgeglichen %s" % time.strftime("%H:%M:%S")
            self.l_abgleich.Foreground = FARBE["freigabe"]
            self.l_abgleich.ToolTip = None

    # ---------------------------------------------------------------- Mit Revit verbunden

    def _revit_auswahl(self, sender, args):
        """Revit-Auswahl (auch Elemente in Verknüpfungen) → Durchbruch hier zeigen. Läuft im API-Kontext."""
        try:
            if not self.l_verbinden.IsChecked or self.zustand is None:
                return
            doc = args.GetDocument()
            uids = []
            try:
                refs = list(args.GetReferences())
            except Exception:
                refs = []
            for r in refs:
                try:
                    if r.LinkedElementId != DB.ElementId.InvalidElementId:
                        li = doc.GetElement(r.ElementId)
                        ld = li.GetLinkDocument() if isinstance(li, DB.RevitLinkInstance) else None
                        e = ld.GetElement(r.LinkedElementId) if ld is not None else None
                    else:
                        e = doc.GetElement(r.ElementId)
                    if e is not None:
                        uids.append(e.UniqueId)
                except Exception:
                    continue
            if not refs:
                uids = [doc.GetElement(i).UniqueId for i in args.GetSelectedElements() if doc.GetElement(i) is not None]
            oids = [self.nach_uid[u] for u in uids if u in self.nach_uid]
            if not oids:
                return
            aktuell = self.mehrfach if len(self.mehrfach) > 1 else ([self.auswahl] if self.auswahl else [])
            if sorted(oids) == sorted(aktuell):
                return                              # kam von hier (Klick in der Liste)
            if len(oids) == 1:
                self._lage_pruefen(doc, oids[0])
            self._im_ui(lambda: self._aus_revit_zeigen(oids))
        except Exception:
            print(traceback.format_exc())

    def _aus_revit_zeigen(self, oids):
        """In Revit gewählte Durchbrüche in der Liste zeigen – Filter lockern, falls sie herausfallen."""
        sichtbar = set(oid for oid, _, _ in self._eintraege()[0])
        if any(o not in sichtbar for o in oids):
            self._sperre = True
            self.l_ich.IsChecked = False
            self.l_status.SelectedIndex = 0
            self.l_stand.SelectedIndex = 0
            self.l_suche.Text = ""
            self._sperre = False
        self.mehrfach = list(oids) if len(oids) > 1 else []
        self.auswahl = oids[0]
        self.liste_zeichnen()
        if len(oids) > 1:
            self.melden("%d Durchbrüche aus Revit – gemeinsam prüfen." % len(oids))

    def _lage_pruefen(self, doc, oid):
        o = self.zustand.objekte.get(oid) if self.zustand else None
        if o is None:
            return
        try:
            tol = getattr(self.projekt, "toleranz_mm", 10) or 10
            self.lage[oid] = ansichten.lage_pruefen(doc, o.daten or {}, tol)
            self.lage[oid]["modell"] = doc.Title
        except Exception as e:
            self.lage[oid] = {"fehler": unicode(e)}

    def _in_revit_markieren(self, oids):
        objekte = [dict(self.zustand.objekte[i].daten or {}) for i in oids if i in self.zustand.objekte]

        def f(uiapp):
            uidoc = uiapp.ActiveUIDocument
            ansichten.mehrere_auswaehlen(uidoc, objekte)
            if len(oids) == 1:
                self._lage_pruefen(uidoc.Document, oids[0])
                self._im_ui(self.detail_zeichnen)
        self.auftrag("In Revit markieren", f)

    # ---------------------------------------------------------------- Liste

    def alles_zeichnen(self):
        if self.zustand is None:
            return
        staende = sorted(set((o.stand or "Ohne Stand") for o in self.zustand.objekte.values()))
        alt = self.l_stand.SelectedItem
        self._sperre = True
        self.l_stand.ItemsSource = ["Alle Stände"] + staende
        self.l_stand.SelectedItem = alt if alt in staende else "Alle Stände"
        weitere = [s for s in self.projekt.status if s["id"] not in ("freigegeben", "abgelehnt")]
        self.d_weitere.ItemsSource = ["Weitere …"] + [s.get("name") or s["id"] for s in weitere]
        self.d_weitere.SelectedIndex = 0
        self._weitere_ids = [None] + [s["id"] for s in weitere]
        self._sperre = False
        self.liste_zeichnen()

    def _eintraege(self):
        z = self.zustand
        e = self.einst
        warten = set(z.wartet_auf(firma=e.get("firma"), rolle=e.get("rolle")))
        filt = STATUS_FILTER[self.l_status.SelectedIndex][0] if self.l_status.SelectedIndex >= 0 else ""
        stand = self.l_stand.SelectedItem if self.l_stand.SelectedIndex > 0 else None
        such = (self.l_suche.Text or "").strip().lower()
        ich = bool(self.l_ich.IsChecked)
        ergebnis, zahlen = [], {"offen": 0, "blockiert": 0, "freigabe": 0, "ich": len(warten)}
        for oid, o in z.objekte.items():
            gs = z.gesamtstatus(oid)
            if not o.entfaellt:
                zahlen[gs["wirkung"]] = zahlen.get(gs["wirkung"], 0) + 1
            if ich and oid not in warten:
                continue
            if filt and gs["wirkung"] != filt:
                continue
            if stand and (o.stand or "Ohne Stand") != stand:
                continue
            d = o.daten or {}
            if such:
                text = " ".join([d.get("nummer") or "", d.get("groesse") or "", d.get("ebene") or ""] +
                                [(v["daten"].get("text") or v["daten"].get("kommentar") or "") for v in o.verlauf]).lower()
                if such not in text:
                    continue
            ergebnis.append((oid, o, gs))
        ergebnis.sort(key=lambda x: (x[1].daten or {}).get("nummer") or "")
        return ergebnis, zahlen

    def liste_zeichnen(self):
        if self._sperre:
            return
        self._sperre = True
        try:
            self.l_liste.Items.Clear()
            if self.zustand is None:
                return
            eintraege, zahlen = self._eintraege()
            self.l_zahlen.Text = "%d in Prüfung · %d abgelehnt · %d frei · %d für mich  –  %d angezeigt" % (
                zahlen.get("offen", 0), zahlen.get("blockiert", 0), zahlen.get("freigabe", 0), zahlen["ich"], len(eintraege))
            gewaehlt = set(self.mehrfach) if len(self.mehrfach) > 1 else set([self.auswahl])
            for oid, o, gs in eintraege[:MAX_ZEILEN]:
                item = self._zeile(oid, o, gs)
                self.l_liste.Items.Add(item)
                if oid in gewaehlt:
                    self.l_liste.SelectedItems.Add(item)
                    if oid == self.auswahl:
                        self.l_liste.ScrollIntoView(item)
            if len(eintraege) > MAX_ZEILEN:
                t = TextBlock()
                t.Text = "… %d weitere – bitte filtern oder suchen" % (len(eintraege) - MAX_ZEILEN)
                t.Foreground = GRAU
                self.l_liste.Items.Add(t)
            if not eintraege:
                t = TextBlock()
                t.Text = "Nichts zu tun – alles erledigt." if self.l_ich.IsChecked else "Keine Durchbrüche für diesen Filter."
                t.Foreground = GRAU
                t.Margin = Thickness(4, 8, 4, 8)
                self.l_liste.Items.Add(t)
        finally:
            self._sperre = False
        self.detail_zeichnen()

    def _zeile(self, oid, o, gs):
        d = o.daten or {}
        p = StackPanel()
        p.Margin = Thickness(2, 3, 2, 3)
        oben = StackPanel()
        oben.Orientation = Orientation.Horizontal
        nr = TextBlock()
        nr.Text = d.get("nummer") or oid
        nr.FontWeight = FontWeights.SemiBold
        st = TextBlock()
        st.Text = "   " + ("entfällt" if o.entfaellt else self._status_name(gs))
        st.Foreground = GRAU if o.entfaellt else FARBE.get(gs["wirkung"], GRAU)
        oben.Children.Add(nr)
        oben.Children.Add(st)
        if o.einreichung in ("neu", "geaendert"):
            m = TextBlock()
            m.Text = "   " + ("neu" if o.einreichung == "neu" else "geändert")
            m.Foreground = ORANGE
            oben.Children.Add(m)
        if self._ueberfaellige_rollen(o, gs):
            u = TextBlock()
            u.Text = "   überfällig"
            u.Foreground = FARBE["blockiert"]
            u.FontWeight = FontWeights.SemiBold
            oben.Children.Add(u)
        info = TextBlock()
        info.Text = " · ".join(x for x in (d.get("ebene"), wirt_text(d), masse_text(d).split(" · ")[0],
                                           "%d/%d" % (gs["pflicht_erfuellt"], gs["pflicht_gesamt"])) if x)
        info.Foreground = GRAU
        info.FontSize = 11.5
        info.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
        p.Children.Add(oben)
        p.Children.Add(info)
        item = ListBoxItem()
        item.Content = p
        item.Tag = oid
        return item

    # ---------------------------------------------------------------- Fristen

    def _runde(self, o):
        z = self.zustand
        st = z.staende.get("%s|%s" % (o.besitzer, o.stand or ""))
        return (st or {}).get("runde") or (o.runden[-1] if o.runden else None)

    def _frist(self, o, rolle=None):
        """Frist der Runde – mit Rolle deren eigene Frist (Terminplan), sonst die der Runde."""
        r = self.zustand.runden.get(self._runde(o)) or {}
        return (rolle and (r.get("rollenfristen") or {}).get(rolle)) or r.get("frist")

    def _ueberfaellige_rollen(self, o, gs):
        if o.entfaellt or gs["wirkung"] != "offen":
            return []
        heute = time.strftime("%Y-%m-%d")
        return [rid for rid, r in gs["rollen"].items()
                if r.get("stufe") == "pflicht" and not r.get("status") and (self._frist(o, rid) or "9") < heute]

    def _status_name(self, gs):
        if gs["status"] == "in_pruefung":
            return "Geändert – in Prüfung" if gs.get("geaendert") else "In Prüfung"
        for s in self.projekt.status:
            if s["id"] == gs["status"]:
                return s.get("name") or s["id"]
        return gs["status"]

    def _gewaehlt(self):
        if self._sperre:
            return
        gewaehlt = [i.Tag for i in self.l_liste.SelectedItems if isinstance(i, ListBoxItem)]
        if not gewaehlt:
            return
        self.mehrfach = gewaehlt if len(gewaehlt) > 1 else []
        if len(gewaehlt) == 1:
            self.auswahl = gewaehlt[0]
        self.detail_zeichnen()
        if self.l_verbinden.IsChecked:
            self._in_revit_markieren(gewaehlt)

    # ---------------------------------------------------------------- Detail und Chat

    def _rollen_name(self, rid):
        for r in (self.projekt.rollen if self.projekt else []):
            if r["id"] == rid:
                return r.get("name") or rid
        return rid or ""

    def _sammel(self):
        """Objekte der Mehrfachauswahl, die noch prüfbar sind."""
        if not self.zustand:
            return []
        return [self.zustand.objekte[i] for i in self.mehrfach
                if i in self.zustand.objekte and not self.zustand.objekte[i].entfaellt]

    def _pill(self, text, wirkung):
        self.d_status.Text = text
        self.d_pill.Background = PILL.get(wirkung, PILL["entfaellt"])
        self.d_pill.Visibility = Visibility.Visible if text else Visibility.Collapsed

    def detail_zeichnen(self):
        self.d_lage_box.Visibility = Visibility.Collapsed
        if len(self.mehrfach) > 1 and self.zustand:
            objekte = [self.zustand.objekte[i] for i in self.mehrfach if i in self.zustand.objekte]
            pruefbar = self._sammel()
            for k in (self.d_frei, self.d_ab, self.d_weitere, self.d_senden, self.d_text, self.d_markieren):
                k.IsEnabled = bool(pruefbar)
            self.d_3d.IsEnabled = self.d_2d.IsEnabled = False
            self.d_nummer.Text = "%d ausgewählt" % len(objekte)
            self._pill("", None)
            nummern = [o.daten.get("nummer") for o in objekte]
            self.d_meta.Text = ", ".join(nummern[:12]) + (" … und %d weitere" % (len(nummern) - 12) if len(nummern) > 12 else "")
            self.d_rollen.Text = ("Gemeinsam prüfen: Jeder Durchbruch bekommt seine eigene Entscheidung mit dem Kommentar."
                                  + ("  %d entfallene werden übersprungen." % (len(objekte) - len(pruefbar))
                                     if len(pruefbar) < len(objekte) else ""))
            self.d_verlauf.Children.Clear()
            return
        o = self.zustand.objekte.get(self.auswahl) if (self.zustand and self.auswahl) else None
        aktiv = o is not None
        for k in (self.d_3d, self.d_2d, self.d_markieren, self.d_frei, self.d_ab, self.d_weitere, self.d_senden, self.d_text):
            k.IsEnabled = aktiv
        self.d_verlauf.Children.Clear()
        if not aktiv:
            self.d_nummer.Text = "Kein Durchbruch gewählt"
            self._pill("", None)
            self.d_meta.Text = ("Durchbruch in der Liste anklicken – oder in Revit wählen (in Verknüpfungen mit Tab)."
                                if self.zustand else "")
            self.d_rollen.Text = ""
            return
        d = o.daten or {}
        gs = self.zustand.gesamtstatus(o.id)
        self.d_nummer.Text = d.get("nummer") or o.id
        self._pill("entfällt" if o.entfaellt else self._status_name(gs), "entfaellt" if o.entfaellt else gs["wirkung"])
        if o.entfaellt:                       # fehlt in der letzten Einreichung: nur noch zur Info
            for k in (self.d_frei, self.d_ab, self.d_weitere):
                k.IsEnabled = False
        frist = self._frist(o)
        ueber = self._ueberfaellige_rollen(o, gs)
        runde = (self.zustand.runden.get(self._runde(o)) or {}).get("name")
        zeilen = [masse_text(d), " · ".join(x for x in (d.get("ebene"), wirt_text(d)) if x),
                  "Stand „%s“ · %s%s%s" % (o.stand or "Ohne Stand", o.besitzer,
                                           (" · " + d["revit_modell"]) if d.get("revit_modell") else "",
                                           (" · " + runde) if runde else ""),
                  ("Frist %s%s" % (_datum(frist), (" – überfällig: " + ", ".join(self._rollen_name(r) for r in ueber)) if ueber else ""))
                  if frist else ""]
        self.d_meta.Text = "\n".join(z for z in zeilen if z)
        self._lage_zeigen(o)
        rollen = []
        for rid, r in sorted(gs["rollen"].items()):
            if not (r.get("stufe") or r.get("status")):
                continue
            wert = (self._status_name({"status": r["status"]}) if r.get("status")
                    else ("neu prüfen" if r.get("veraltet") else "offen"))
            rollen.append("%s%s: %s" % (self._rollen_name(rid), " (Pflicht)" if r.get("stufe") == "pflicht" else "", wert))
        self.d_rollen.Text = "Freigaben:  " + "  ·  ".join(rollen) if rollen else ""
        for ev in o.verlauf:
            self.d_verlauf.Children.Add(self._chat(ev))
        self.d_scroll.ScrollToEnd()

    def _lage_zeigen(self, o):
        """Abgleich mit dem Modell: gleicher Stand wie eingereicht?"""
        l = self.lage.get(o.id)
        if not l:
            return
        if l.get("fehler"):
            text, farbe = "Lage nicht prüfbar: %s" % l["fehler"], LAGE_WARN
        elif not l.get("gefunden"):
            text, farbe = ("✗ In „%s“ und seinen Verknüpfungen nicht gefunden – die Verknüpfung ist evtl. ein anderer "
                           "Stand als eingereicht (oder der Durchbruch wurde gelöscht)." % l.get("modell", "")), LAGE_FEHLT
        elif l.get("abweichung_mm") is None:
            text, farbe = "Im Modell gefunden (%s) – Lage nicht vergleichbar." % l["wo"], LAGE_WARN
        elif l.get("gleich"):
            text, farbe = ("✓ Im Modell wie eingereicht (%s, Abweichung %d mm) – es wird derselbe Stand geprüft."
                           % (l["wo"], l["abweichung_mm"])), LAGE_OK
        else:
            text, farbe = ("⚠ Lage weicht ab: bis %d mm (%s). Das Modell hier ist nicht der eingereichte Stand – "
                           "geprüft wird die Einreichung." % (l["abweichung_mm"], l["wo"])), LAGE_WARN
        self.d_lage.Text = text
        self.d_lage_box.Background = farbe
        self.d_lage_box.Visibility = Visibility.Visible

    def _chat(self, ev):
        """Ein Eintrag im Verlauf wie im Viewer: eigene Nachrichten rechts, Status als farbige Zeile."""
        d = ev.get("daten") or {}
        e = self.einst
        eigen = ev.get("firma") == e.get("firma") and ev.get("name") == e.get("name")
        kopf = TextBlock()
        kopf.Text = "%s · %s · %s" % (ev.get("name"), self._rollen_name(ev.get("rolle")), _zeit(ev.get("zeit")))
        kopf.Foreground = GRAU
        kopf.FontSize = 10.5
        aussen = StackPanel()
        aussen.Margin = Thickness(0, 0, 0, 8)
        aussen.HorizontalAlignment = HorizontalAlignment.Right if eigen else HorizontalAlignment.Left
        kopf.HorizontalAlignment = aussen.HorizontalAlignment

        def blase(text):
            b = Border()
            b.CornerRadius = CornerRadius(10)
            b.Padding = Thickness(10, 6, 10, 6)
            b.Background = BLASE_EIGEN if eigen else BLASE_ANDERE
            b.MaxWidth = 460
            t = TextBlock()
            t.Text = text
            t.TextWrapping = TextWrapping.Wrap
            b.Child = t
            return b

        if ev["art"] == "nachricht":
            aussen.Children.Add(blase(d.get("text") or ""))
            aussen.Children.Add(kopf)
            return aussen
        if ev["art"] == "status":
            name = self._status_name({"status": d.get("wert")})
            farbe = FARBE.get(self.projekt.wirkung(d.get("wert")), TEXT)
        elif ev["art"] == "eingereicht":
            name = {"neu": "eingereicht", "geaendert": "geändert eingereicht"}.get(d.get("einreichung"), "eingereicht")
            farbe = GRAU
        else:
            name, farbe = ev["art"], GRAU
        zeile = TextBlock()
        zeile.Text = name + ("  (Sammelprüfung)" if d.get("sammel") else "")
        zeile.Foreground = farbe
        zeile.FontWeight = FontWeights.SemiBold
        zeile.HorizontalAlignment = aussen.HorizontalAlignment
        aussen.Children.Add(zeile)
        if d.get("kommentar"):
            aussen.Children.Add(blase(d["kommentar"]))
        aussen.Children.Add(kopf)
        return aussen

    # ---------------------------------------------------------------- Handeln

    def _objekt(self):
        return self.zustand.objekte.get(self.auswahl) if (self.zustand and self.auswahl) else None

    def _nach_schreiben(self, text):
        self.d_text.Text = ""
        self.zustand = berechne(self.ablage.alle(), self.projekt)
        self.liste_zeichnen()
        self.melden(text)

    def _schreiben(self, art, daten):
        o = self._objekt()
        if o is None or self.ablage is None:
            return
        try:
            self.ablage.schreibe(art, o.id, daten)
        except Exception as e:
            self.melden("Speichern fehlgeschlagen: %s" % e, fehler=True)
            return
        self._nach_schreiben("Gespeichert – erscheint im Viewer und bei den anderen, sobald der Ordner abgeglichen ist.")

    def _sammel_schreiben(self, wert, kommentar):
        objekte = self._sammel()
        if not objekte or self.ablage is None:
            self.melden("Keiner der ausgewählten Durchbrüche ist prüfbar.", fehler=True)
            return
        try:
            self.ablage.schreibe("sammel", None, {"objekte": dict((o.id, o.geometrie_hash) for o in objekte),
                                                  "wert": wert, "kommentar": kommentar})
        except Exception as e:
            self.melden("Speichern fehlgeschlagen: %s" % e, fehler=True)
            return
        self.mehrfach = []
        self._nach_schreiben("%d Durchbrüche %s – erscheint bei den anderen, sobald der Ordner abgeglichen ist."
                             % (len(objekte), "entschieden" if wert else "kommentiert"))

    def _entscheiden(self, wert):
        kommentar = (self.d_text.Text or "").strip() or None
        if wert == "abgelehnt" and not kommentar:
            self.melden("Bitte beim Ablehnen kurz begründen (Textfeld).", fehler=True)
            return
        if len(self.mehrfach) > 1:
            self._sammel_schreiben(wert, kommentar)
            return
        o = self._objekt()
        if o is None:
            return
        self._schreiben("status", {"wert": wert, "geometrie_hash": o.geometrie_hash, "kommentar": kommentar})

    def _weitere(self):
        if self._sperre or self.d_weitere.SelectedIndex <= 0:
            return
        wert = self._weitere_ids[self.d_weitere.SelectedIndex]
        self._sperre = True
        self.d_weitere.SelectedIndex = 0
        self._sperre = False
        self._entscheiden(wert)

    def _nachricht(self):
        text = (self.d_text.Text or "").strip()
        if not text:
            self.melden("Bitte erst eine Nachricht eingeben.", fehler=True)
            return
        if len(self.mehrfach) > 1:
            self._sammel_schreiben(None, text)
            return
        self._schreiben("nachricht", {"text": text})

    def _zeigen(self, art):
        if art == "markieren" and len(self.mehrfach) > 1:
            self._in_revit_markieren(list(self.mehrfach))
            return
        o = self._objekt()
        if o is None:
            return
        objekt, einst, oid = dict(o.daten or {}), dict(self.einst), o.id

        def f(uiapp):
            if art == "3d":
                gefunden, markiert = ansichten.zeige_3d(uiapp, objekt, einst)
            elif art == "2d":
                gefunden, markiert = ansichten.zeige_2d(uiapp, objekt, einst)
            else:
                gefunden = markiert = ansichten.auswaehlen(uiapp, objekt)
            self._lage_pruefen(uiapp.ActiveUIDocument.Document, oid)
            if not gefunden:
                self.melden("Der Durchbruch ist in diesem Modell und seinen Verknüpfungen nicht zu finden.", fehler=True)
            elif not markiert:
                self.melden("Ansicht gezeigt; den Durchbruch selbst gibt es im Modell nicht (mehr).")
            else:
                self.melden("")
            self._im_ui(self.detail_zeichnen)
        self.auftrag("In Revit zeigen", f)


# ------------------------------------------------------------------ Öffnen

def oeffnen(doc):
    """Aus dem Knopf: das eine Prüffenster öffnen bzw. nach vorne holen."""
    f = System.AppDomain.CurrentDomain.GetData(SCHLUESSEL)
    if f is not None:
        try:
            if f.WindowState == System.Windows.WindowState.Minimized:
                f.WindowState = System.Windows.WindowState.Normal
            f.Activate()
            f.dokument(doc)
            return f
        except Exception:
            pass                       # altes Fenster aus einer früheren pyRevit-Sitzung
    f = PruefFenster(doc)
    System.AppDomain.CurrentDomain.SetData(SCHLUESSEL, f)
    f.show()
    return f
