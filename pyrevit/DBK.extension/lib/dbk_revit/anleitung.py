# -*- coding: utf-8 -*-
"""Anleitung Closed BIM als PDF – mit aktuellen Bildern der Dialoge.

Jeder Dialog legt beim Benutzen ein Bild von sich ab (``aufnehmen``) – nur auf diesem Rechner, unter
%APPDATA%\\DBK\\anleitung (die Bilder zeigen echte Modelle und gehören nicht ins Repo). Der Knopf „?“ baut daraus die
Anleitung neu und öffnet sie (``oeffnen``). So bleiben die Bilder immer auf dem Stand der Oberfläche."""
from __future__ import unicode_literals

import os
import time
import traceback

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System.IO import File, FileMode, FileStream, MemoryStream
from System.Windows import Rect
from System.Windows.Media import DrawingVisual, PixelFormats, VisualBrush
from System.Windows.Media.Imaging import (BitmapCacheOption, BitmapCreateOptions, BitmapFrame, JpegBitmapDecoder,
                                          JpegBitmapEncoder, RenderTargetBitmap)

from .pdf import BREITE, HOEHE, Dokument, umbrechen

ORDNER = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DBK", "anleitung")
DATEI = os.path.join(ORDNER, "DBK Closed BIM - Anleitung.pdf")


# ------------------------------------------------------------------ Bilder der Dialoge

def aufnehmen(fenster, name):
    """Bild des Fensterinhalts als JPEG ablegen (Fehler werden still übergangen – das Bild ist Zugabe)."""
    try:
        inhalt = fenster.Content
        inhalt.UpdateLayout()
        m = inhalt.Margin
        w, h = inhalt.ActualWidth, inhalt.ActualHeight
        if w < 10 or h < 10:
            return None
        gw, gh = w + m.Left + m.Right, h + m.Top + m.Bottom
        dv = DrawingVisual()
        dc = dv.RenderOpen()
        dc.DrawRectangle(fenster.Background, None, Rect(0, 0, gw, gh))
        dc.DrawRectangle(VisualBrush(inhalt), None, Rect(m.Left, m.Top, w, h))
        dc.Close()
        s = 1.5                                 # schärfer im PDF
        bmp = RenderTargetBitmap(int(gw * s), int(gh * s), 96 * s, 96 * s, PixelFormats.Pbgra32)
        bmp.Render(dv)
        enc = JpegBitmapEncoder()
        enc.QualityLevel = 88
        enc.Frames.Add(BitmapFrame.Create(bmp))
        if not os.path.isdir(ORDNER):
            os.makedirs(ORDNER)
        pfad = os.path.join(ORDNER, name + ".jpg")
        fs = FileStream(pfad, FileMode.Create)
        try:
            enc.Save(fs)
        finally:
            fs.Close()
        return pfad
    except Exception:
        print(traceback.format_exc())
        return None


def _bild_laden(name):
    """(JPEG-Bytes, Breite px, Höhe px, Stand) oder None."""
    pfad = os.path.join(ORDNER, name + ".jpg")
    if not os.path.isfile(pfad):
        return None
    daten = File.ReadAllBytes(pfad)
    dec = JpegBitmapDecoder(MemoryStream(daten), BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad)
    f = dec.Frames[0]
    return daten, f.PixelWidth, f.PixelHeight, time.strftime("%d.%m.%Y", time.localtime(os.path.getmtime(pfad)))


# ------------------------------------------------------------------ Inhalt

INHALT = [
    ("titel", "Closed BIM – Schlitze & Durchbrüche mit der Architektur"),
    ("text", "Die Architektur prüft unsere Durchbrüche in Revit – in einem eigenen S&D-Modell, das nur enthält, was in "
             "unserer 3D-Ansicht sichtbar ist. Jedes Fachmodell (HLS, ELT …) hat sein eigenes S&D-Modell; alle nutzen "
             "dasselbe Werkzeug im Reiter DBK, Bereich Closed BIM."),
    ("h2", "Der Ablauf auf einen Blick"),
    ("liste", ["Einmalig: S&D-Modell erstellen, in ACC ablegen, bei uns über Collaboration verknüpfen.",
               "Die Architektur prüft: setzt DBK_ARC_Freigabe (Ja/Nein) und schreibt DBK_ARC_Kommentar.",
               "Unstimmigkeiten anzeigen: Prüfung der Architektur ansehen und in unser Modell übernehmen.",
               "S&D aktualisieren: unsere Änderungen ins S&D-Modell eintragen, dann synchronisieren – in ACC "
               "entsteht die nächste Version."]),
    ("bild", "ablauf", "Dialog „Ablauf“ (Knopf Ablauf)"),
    ("knoepfe", [("Neue Revit-Datei …", "Nur beim ersten Mal: S&D-Modell erstellen."),
                 ("Unstimmigkeiten …", "Öffnet „Unstimmigkeiten“ (auch eigener Knopf im Reiter)."),
                 ("Aktualisieren …", "Öffnet „S&D aktualisieren“ (auch eigener Knopf im Reiter)."),
                 ("ändern", "Ordner für die Sicherungen der S&D-Modelle."),
                 ("? Anleitung", "Diese Anleitung – mit den aktuellen Bildern der Dialoge.")]),

    ("seite", None),
    ("h1", "1  S&D-Modell erstellen (einmalig)"),
    ("text", "Kopiert alles, was in der gewählten 3D-Ansicht sichtbar ist, in eine eigene Revit-Datei – gleiche Lage, "
             "gleiche Koordinaten, je Ebene ein Grundriss, eine 3D-Ansicht und die Bauteilliste „S&D Liste“."),
    ("liste", ["Durchbrüche sind die Exemplare der Kategorie Allgemeines Modell. Nur sie prüft die Architektur.",
               "Alles andere Sichtbare geht mit – z. B. Leerrohre, Dosen, Kabeltrassen. Es dient der Architektur als "
               "Bezug und wird beim Aktualisieren einzeln nachgeführt.",
               "Nicht mit: Verknüpfungen, CAD-Importe, Systeme, Räume, Linien, Gruppen, verschachtelte Teile. Dämmungen "
               "kommen mit ihrem Rohr.",
               "Die 3D-Ansicht vorher bewusst einrichten: Was sichtbar ist (Kategorien, Filter, Schnittbereich), geht "
               "an die Architektur."]),
    ("bild", "export_neu", "Dialog „Neues S&D-Modell erstellen“"),
    ("knoepfe", [("ändern", "Andere 3D-Ansicht wählen."),
                 ("…", "Speicherort der neuen Datei."),
                 ("Erstellen", "Datei anlegen und speichern. Danach einmal in ACC ablegen und bei uns verknüpfen.")]),

    ("seite", None),
    ("h1", "2  Unstimmigkeiten anzeigen"),
    ("text", "Vergleicht unsere Durchbrüche mit einem S&D-Modell und holt die Prüfung der Architektur zu uns. Das "
             "S&D-Modell bleibt dabei unverändert – es muss nur verknüpft (oder geöffnet) sein."),
    ("liste", ["S&D-Modell: Die Liste zeigt alle geladenen Verknüpfungen und geöffneten Modelle. Oben stehen die "
               "S&D-Modelle, die zu unseren Durchbrüchen passen („… Durchbrüche, … von uns“); Modelle ohne "
               "DBK-Kennung stehen als „kein S&D-Modell“ darunter.",
               "Zuordnung über DBK_ID; fehlt sie, über die Lage (50 mm Fangbereich).",
               "Toleranz: ab welcher Abweichung (mm) Lage oder Größe als geändert gilt."]),
    ("bild", "unstimmigkeiten", "Fenster „Unstimmigkeiten“"),
    ("knoepfe", [("Neu laden", "Lädt die Verknüpfung neu (letzter synchronisierter Stand der Architektur) und "
                               "vergleicht neu."),
                 ("Vergleichen", "Vergleich mit dem gewählten Modell."),
                 ("Zeigen", "Filter: Handlungsbedarf, Neues von der Architektur, Abweichungen, freigegeben …"),
                 ("In Revit markieren", "Gewählte Zeilen bei uns auswählen und heranzoomen – das Fenster bleibt offen."),
                 ("Übernehmen", "DBK_ARC_Freigabe und DBK_ARC_Kommentar an unsere Durchbrüche schreiben (gewählte "
                                "Zeilen, sonst alle). Häkchen: was übernommen wird; „nur unveränderte“ lässt "
                                "Durchbrüche aus, die bei uns inzwischen verschoben oder geändert sind."),
                 ("Bericht (PDF)", "Prüfbericht: Liste aller Durchbrüche mit Freigabe, danach je Durchbruch eine "
                                   "halbe Seite mit Nummer, Freigabe, Kommentar und Änderung.")]),
    ("text", "Danach unser Modell synchronisieren, damit die Kollegen die übernommenen Freigaben sehen."),

    ("seite", None),
    ("h1", "3  S&D aktualisieren"),
    ("text", "Ein Lauf in beide Richtungen: holt die Prüfung der Architektur zu uns und trägt unsere Änderungen ins "
             "S&D-Modell ein – nur die Abweichungen. Vorher das S&D-Modell aus ACC in Revit öffnen (zusätzlich zu "
             "unserem Modell) und zurück in unser Modell wechseln. Die Vorschau erscheint sofort; geändert wird erst "
             "mit „Aktualisieren“."),
    ("bild", "export_aktualisieren", "Dialog „S&D aktualisieren“"),
    ("knoepfe", [("zu uns", "Freigaben und Kommentare der Architektur, die in unser Modell übernommen werden."),
                 ("ersetzen", "Bei uns verschoben, in der Größe oder im Typ geändert: im S&D-Modell ersetzt, "
                              "DBK_Aenderung „Geändert … – bitte erneut prüfen“. Der Kommentar bleibt."),
                 ("neu", "Bei uns neu: kommt hinzu, DBK_Aenderung „Neu“."),
                 ("entfällt", "Bei uns nicht mehr sichtbar: DBK_Aenderung „Entfällt“; im nächsten Lauf gelöscht."),
                 ("unverändert", "Bleibt unangetastet. Ein erledigter Hinweis (geprüft) wird geleert."),
                 ("Neu vergleichen", "Vorschau neu berechnen."),
                 ("Aktualisieren", "Erst Sicherung des S&D-Modells (Excel, JSON), dann übernehmen und eintragen. "
                                   "Gespeichert wird nicht.")]),
    ("liste", ["Weitere Elemente (Leerrohre …) werden genauso einzeln abgeglichen: geändert, neu, entfällt. Ihr Hinweis "
               "in DBK_Aenderung gilt eine Runde und wird beim nächsten Lauf geleert.",
               "Elemente, die gerade jemand bearbeitet, werden ausgelassen und mit Namen genannt – sie kommen beim "
               "nächsten Lauf dran.",
               "Danach im S&D-Modell kontrollieren (Bauteilliste „S&D Liste“) und synchronisieren = nächste Version in "
               "ACC. Passt etwas nicht: S&D-Modell ohne Speichern schließen.",
               "Zum Schluss unser Modell synchronisieren und der Architektur Bescheid geben."]),

    ("seite", None),
    ("h1", "4  Parameter"),
    ("text", "Alle DBK-Parameter liegen in der Gruppe „Abhängigkeiten“ und haben feste GUIDs – in jedem Modell dieselben."),
    ("knoepfe", [("DBK_ID", "Kennung des Originals in unserem Modell. Nicht ändern. Im S&D-Modell an allen Elementen."),
                 ("DBK_ARC_Freigabe", "Ja/Nein der Architektur; leer = noch nicht geprüft. Nur Durchbrüche."),
                 ("DBK_ARC_Kommentar", "Kommentar, Rückfrage oder Grund der Ablehnung. Nur Durchbrüche."),
                 ("DBK_Aenderung", "Für die Architektur: Neu / Geändert … – bitte erneut prüfen / Entfällt. Leer, wenn "
                                   "nichts zu tun ist.")]),
    ("h2", "Für die Architektur"),
    ("liste", ["S&D-Modell aus ACC öffnen (oder verknüpfen und Werte in einer Kopie pflegen – nach Absprache).",
               "In der Bauteilliste „S&D Liste“ nach DBK_Aenderung filtern: dort steht, was zu tun ist.",
               "DBK_ARC_Freigabe setzen, bei Bedarf DBK_ARC_Kommentar schreiben, synchronisieren."]),
    ("h2", "Gut zu wissen"),
    ("liste", ["Jedes Fachmodell hat sein eigenes S&D-Modell – das Werkzeug schlägt das passende vor („… von uns“).",
               "Was in unserer 3D-Ansicht fehlt, gilt als entfallen. Ansicht nicht versehentlich filtern.",
               "Die Sicherungen (Excel, JSON) liegen im Sicherungsordner, je Lauf ein Unterordner mit Datum.",
               "Diese Anleitung entsteht auf diesem Rechner neu, sobald „?“ gedrückt wird; die Bilder zeigen den Stand "
               "der Dialoge beim letzten Öffnen."]),
]


# ------------------------------------------------------------------ PDF setzen

RAND = 50
TEXT, GRAU, BLAU = (24, 24, 27), (113, 113, 122), (24, 95, 165)


class _Fluss(object):
    def __init__(self, d):
        self.d, self.s, self.y = d, None, 0
        self.neue_seite()

    def neue_seite(self):
        self.s = self.d.seite()
        self.y = RAND + 10

    def platz(self, h):
        if self.y + h > HOEHE - RAND:
            self.neue_seite()

    @property
    def breite(self):
        return BREITE - 2 * RAND

    def text(self, t, groesse=10.5, fett=False, farbe=TEXT, einzug=0, abstand=6):
        for z in umbrechen(t, self.breite - einzug, groesse, fett):
            self.platz(groesse * 1.45)
            self.y += groesse * 1.1
            self.s.text(RAND + einzug, self.y, z, groesse, fett, farbe)
            self.y += groesse * 0.35
        self.y += abstand


def oeffnen():
    """Anleitung mit den aktuellen Bildern bauen und öffnen. Gibt den Pfad."""
    from .fenster import datei_oeffnen
    pfad = erstellen()
    datei_oeffnen(pfad)
    return pfad


def erstellen(ziel=DATEI):
    """Anleitung mit den aktuellen Bildern als PDF schreiben. Gibt den Pfad."""
    d = Dokument("DBK Closed BIM – Anleitung")
    f = _Fluss(d)
    for eintrag in INHALT:
        art = eintrag[0]
        if art == "seite":
            f.neue_seite()
        elif art == "titel":
            f.text(eintrag[1], 19, True, abstand=2)
            f.text("Stand der Anleitung: %s" % time.strftime("%d.%m.%Y"), 9, False, GRAU, abstand=12)
        elif art == "h1":
            f.text(eintrag[1], 15, True, BLAU, abstand=8)
        elif art == "h2":
            f.y += 6
            f.text(eintrag[1], 12, True, abstand=4)
        elif art == "text":
            f.text(eintrag[1])
        elif art == "liste":
            for p in eintrag[1]:
                zeilen = umbrechen(p, f.breite - 14, 10.5)
                for k, z in enumerate(zeilen):
                    f.platz(15)
                    f.y += 11.5
                    if k == 0:
                        f.s.text(RAND + 2, f.y, "•", 10.5, True, BLAU)
                    f.s.text(RAND + 14, f.y, z, 10.5)
                    f.y += 3.7
                f.y += 3
            f.y += 4
        elif art == "knoepfe":
            for name, beschreibung in eintrag[1]:
                zeilen = umbrechen(beschreibung, f.breite - 135, 10)
                f.platz(14.5 * len(zeilen) + 6)
                f.y += 11
                f.s.text(RAND, f.y, name, 10, True)
                for k, z in enumerate(zeilen):
                    if k:
                        f.y += 14.5
                    f.s.text(RAND + 135, f.y, z, 10)
                f.y += 7
                f.s.linie(RAND, f.y, BREITE - RAND, f.y, (235, 235, 238))
                f.y += 2
            f.y += 10
        elif art == "bild":
            b = _bild_laden(eintrag[1])
            if b is None:
                f.platz(60)
                f.s.rechteck(RAND, f.y, f.breite, 44, fuellung=(244, 244, 245))
                f.s.text(RAND + 12, f.y + 26, "%s – das Bild erscheint, sobald der Dialog einmal geöffnet wurde."
                         % eintrag[2], 9.5, False, GRAU)
                f.y += 58
                continue
            daten, w, h, stand = b
            bb = f.breite
            bh = bb * h / float(w)
            if bh > 380:                       # sehr hohe Dialoge kleiner
                bh = 380
                bb = bh * w / float(h)
            f.platz(bh + 30)
            name = d.bild_hinzu(daten, w, h)
            f.s.rechteck(RAND - 0.5, f.y - 0.5, bb + 1, bh + 1, rand=(212, 212, 216))
            f.s.bild(name, RAND, f.y, bb, bh)
            f.y += bh + 13
            f.s.text(RAND, f.y, "%s – Stand %s" % (eintrag[2], stand), 8.5, False, GRAU)
            f.y += 16
    n = len(d.seiten)
    for k, s in enumerate(d.seiten):
        s.text_rechts(BREITE - RAND, HOEHE - 24, "Seite %d von %d" % (k + 1, n), 8, False, GRAU)
    if not os.path.isdir(os.path.dirname(ziel)):
        os.makedirs(os.path.dirname(ziel))
    try:
        return d.speichern(ziel)
    except Exception:                           # alte Fassung gerade im PDF-Betrachter offen
        return d.speichern(ziel.replace(".pdf", " %s.pdf" % time.strftime("%H%M%S")))
