# -*- coding: utf-8 -*-
"""Eigene WPF-Fenster ohne pyRevit-Dialoge: XAML laden (mit gemeinsamem Stil), Revit als Besitzer, Datei-/Ordnerwahl,
Meldungen und ein ExternalEvent für freie (nicht modale) Fenster."""
from __future__ import unicode_literals

import io
import os
import traceback

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System import Action
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Markup import XamlReader
from System.Windows.Threading import DispatcherPriority
from Autodesk.Revit import UI

UI_ORDNER = os.path.join(os.path.dirname(__file__), "ui")


def _xaml(name):
    with io.open(os.path.join(UI_ORDNER, name), encoding="utf-8") as f:
        text = f.read()
    with io.open(os.path.join(UI_ORDNER, "stil.xaml"), encoding="utf-8") as f:
        stil = f.read()
    return text.replace("<!--STIL-->", stil)


class Fenster(object):
    """Ein WPF-Fenster aus ``ui/<name>``; benannte Elemente sind als Attribute erreichbar (self.b_los …)."""

    def __init__(self, name, besitzer=None):
        self.fenster = XamlReader.Parse(_xaml(name))
        if besitzer:
            WindowInteropHelper(self.fenster).Owner = besitzer

    def __getattr__(self, name):
        if name.startswith("_") or name == "fenster":
            raise AttributeError(name)
        el = self.fenster.FindName(name)
        if el is None:
            raise AttributeError(name)
        return el

    def modal(self):
        return self.fenster.ShowDialog()

    def zeigen(self):
        self.fenster.Show()
        self.fenster.Activate()

    def schliessen(self):
        self.fenster.Close()

    def rendern(self):
        """Anzeige jetzt aktualisieren (vor langen Revit-Aufrufen im selben Thread)."""
        self.fenster.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.Background)


def besitzer(uiapp):
    try:
        return uiapp.MainWindowHandle
    except Exception:
        return None


def datei_oeffnen(pfad):
    """Datei mit dem Standardprogramm öffnen (PDF-Betrachter …)."""
    try:
        clr.AddReference("System.Diagnostics.Process")      # .NET 8: eigene Assembly, im frischen Lauf nicht geladen
    except Exception:
        pass
    from System.Diagnostics import Process, ProcessStartInfo
    p = ProcessStartInfo(pfad)
    p.UseShellExecute = True
    Process.Start(p)


def datei_speichern(titel, vorschlag, ordner=None, filter="Revit-Projekt (*.rvt)|*.rvt"):
    from Microsoft.Win32 import SaveFileDialog
    d = SaveFileDialog()
    d.Title = titel
    d.Filter = filter
    d.FileName = vorschlag
    if ordner and os.path.isdir(ordner):
        d.InitialDirectory = ordner
    return d.FileName if d.ShowDialog() else None


def ordner_waehlen(titel, start=None):
    from Microsoft.Win32 import OpenFolderDialog
    d = OpenFolderDialog()
    d.Title = titel
    if start and os.path.isdir(start):
        d.InitialDirectory = start
    return d.FolderName if d.ShowDialog() else None


def meldung(titel, text, besitzer_handle=None, frage=False):
    """Eigene Meldung bzw. Frage (Ja/Nein). Gibt True bei OK/Ja."""
    f = Fenster("meldung.xaml", besitzer_handle)
    f.fenster.Title = titel
    f.t_titel.Text = titel
    f.t_text.Text = text
    ergebnis = [False]

    def ja(s, a):
        ergebnis[0] = True
        f.schliessen()
    f.b_ja.Click += ja
    f.b_nein.Click += lambda s, a: f.schliessen()
    if frage:
        f.b_ja.Content, f.b_nein.Content = "Ja", "Nein"
    else:
        f.b_ja.Content = "OK"
        from System.Windows import Visibility
        f.b_nein.Visibility = Visibility.Collapsed
    f.modal()
    return ergebnis[0]


class _Auftraege(UI.IExternalEventHandler):
    def __init__(self, fehler):
        self.liste, self.fehler = [], fehler

    def Execute(self, uiapp):
        while self.liste:
            titel, f = self.liste.pop(0)
            try:
                f(uiapp)
            except Exception as e:
                print(traceback.format_exc())
                self.fehler("%s: %s" % (titel, e))

    def GetName(self):
        return "DBK Closed BIM"


class Warteschlange(object):
    """Revit-API aus freien Fenstern: Aufträge laufen über ein ExternalEvent im API-Kontext."""

    def __init__(self, fehler=lambda t: None):
        self._h = _Auftraege(fehler)
        self._e = UI.ExternalEvent.Create(self._h)

    def auftrag(self, titel, f):
        self._h.liste.append((titel, f))
        self._e.Raise()
