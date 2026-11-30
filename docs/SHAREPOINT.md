# Projektordner über SharePoint / OneDrive

Die Durchbruchskoordinierung braucht keinen Server: Alle Beteiligten arbeiten im **selben Ordner**, den
OneDrive auf jeden Rechner synchronisiert. Jede Firma schreibt nur in ihren eigenen Unterordner
(`ereignisse/<Firma>/`), deshalb gibt es keine Schreibkonflikte.

```
<Projektordner>/
  projekt.json              Rollen, Prüfpflicht, Status, Toleranz (ändert nur die anlegende Firma)
  ereignisse/<Firma>/       ein JSON je Eintrag (Einreichen, Prüfen, Kommentar, Termin …)
  modelle/<Kürzel>/         Modelle (IFC/FBX/Fragments) und 2D-Pläne
  pruefsets/                Einstellungen je Firma (Revit-Werkzeug)
```

---

## 1. Bibliothek anlegen (einmal, durch die federführende Firma)

1. In SharePoint (oder im Teams-Kanal unter *Dateien*) eine Dokumentbibliothek bzw. einen Ordner
   „Durchbruchskoordinierung“ anlegen.
2. Allen Beteiligten **Bearbeiten**-Rechte auf diesen Ordner geben – jede Firma muss ihren eigenen
   Unterordner anlegen und Modelle ablegen können.
3. Den Ordner synchronisieren (Schritt 2) und in Revit im Werkzeug **Durchbruchskoordination › Projekt**
   als Projektordner wählen. Ist er leer, legt das Werkzeug `projekt.json` an; damit ist Ihre Firma
   die anlegende Firma (nur sie ändert später Rollen, Prüfpflicht und Toleranz – im Viewer unter **Projekt ⚙**).

## 2. Ordner auf jeden Rechner holen (alle Beteiligten)

1. Bibliothek im Browser öffnen, in den Ordner „Durchbruchskoordinierung“ wechseln.
2. **Synchronisieren** wählen (oder *Verknüpfung zu „Meine Dateien“ hinzufügen*). Der Ordner erscheint im
   Explorer unter dem Firmennamen bzw. unter OneDrive.
3. Im Explorer Rechtsklick auf den Ordner › **Immer auf diesem Gerät beibehalten**. Sonst lädt OneDrive
   Dateien erst beim Öffnen – das Werkzeug sieht dann eventuell nicht alles.
4. Revit: Werkzeug **Durchbruchskoordination › Projekt › Projektordner wählen** → diesen Ordner.
   Viewer: beim Start **Ordner wählen** → diesen Ordner (Chrome oder Edge).

## 3. Externe Firmen (Gäste)

- Externe Firmen werden in SharePoint als **Gäste** eingeladen und bekommen Bearbeiten-Rechte auf den Ordner.
- Damit ein Gast den Ordner **synchronisieren** kann, muss die IT des einladenden Unternehmens das Synchronisieren
  für Gäste zulassen (OneDrive-Synchronisierung von Bibliotheken anderer Organisationen). **Vor dem Projektstart
  mit der IT klären** – ohne synchronisierten Ordner können Gäste weder Viewer noch Revit-Werkzeug nutzen.
- Der Gast meldet sich in OneDrive mit seinem eigenen Geschäftskonto an und wählt im Browser beim Ordner
  **Synchronisieren**.
- Jede Firma braucht in Revit bzw. im Viewer einen eindeutigen **Firmennamen** – er bestimmt den Unterordner.

## 4. Viewer bereitstellen

Der Viewer ist eine Web-Seite ohne Server-Logik (Ordner `web/`). Er öffnet den synchronisierten Ordner direkt
(File System Access API) und läuft nur über `https://` oder `localhost`:

- **Am eigenen Rechner**: `py werkzeuge/devserver.py --projekt "<Pfad zum synchronisierten Ordner>"`, dann
  <http://127.0.0.1:8765/> öffnen.
- **Für alle**: den Ordner `web/` auf einem internen Web-Server (HTTPS) ablegen; beim Öffnen fragt der Viewer
  nach dem Projektordner.

## 5. Ist alles angekommen? – Anzeige „abgeglichen“

Oben rechts im Viewer (und oben im Revit-Fenster **Durchbruchsprüfung**):

| Anzeige | Bedeutung |
|---|---|
| ● grün „abgeglichen 14:32:10“ | Ordner gelesen, von allen Firmen ist jeder Eintrag lückenlos da |
| ● gelb „3 Eintr. unterwegs“ | Jede Firma nummeriert ihre Einträge fortlaufend – hier fehlen Nummern, die Dateien sind noch nicht synchronisiert. Klick zeigt, bei welcher Firma |
| ● gelb ohne Zahl | länger als eine Minute nicht gelesen (Fenster im Hintergrund) |
| ● rot „Ordner nicht erreichbar“ | Ordner nicht lesbar (verschoben, OneDrive abgemeldet, Netzlaufwerk weg) |

Bleibt „unterwegs“ länger stehen: OneDrive-Symbol in der Taskleiste prüfen (angehalten? Fehler?), „Immer auf
diesem Gerät beibehalten“ setzen, bei der betroffenen Firma nachfragen. Eigene Einträge sind sofort gespeichert;
ob OneDrive sie schon hochgeladen hat, zeigt das OneDrive-Symbol am Ordner.

## 6. Regeln für den Alltag

- **Nichts im Ordner von Hand umbenennen, verschieben oder löschen.** Einträge werden nie geändert, nur ergänzt.
- Modelle (IFC/FBX) können groß sein – OneDrive braucht beim ersten Mal etwas Zeit. Der Viewer legt daneben
  kompakte Fassungen (`.frag`, `.dbkg`) ab; die nächsten Öffnungen sind schnell.
- Kommt eine Datei doppelt an (OneDrive-Konflikt „-PC-Name“), ist das unschädlich: Jeder Eintrag hat eine
  eindeutige ID.
- Keine Ordner-Kopien weitergeben – immer den synchronisierten Ordner nutzen.

---

## Checkliste erster Projekttest

- [ ] Bibliothek angelegt, Rechte für alle Firmen (intern und Gäste) vergeben
- [ ] IT: Synchronisieren für Gäste freigegeben
- [ ] Jede Firma: Ordner synchronisiert, „Immer auf diesem Gerät beibehalten“
- [ ] Federführende Firma: Projekt in Revit angelegt, im Viewer unter **Projekt ⚙** Rollen, Prüfpflicht und Toleranz gesetzt
- [ ] TGA/ELT/Labor (Revit): Modelle über **Ansichten** veröffentlicht, Durchbruch-Stand eingereicht
- [ ] Architektur/Tragwerk: eigene Modelle als IFC hochgeladen (Viewer **+ Modell laden**) bzw. aus Revit veröffentlicht, Lage geprüft (⌖ Ausrichten)
- [ ] Firmen ohne Revit-Werkzeug: Durchbrüche als IFC über **Prüflauf › + Prüflauf** eingereicht
- [ ] Prüfung im Viewer bzw. im Revit-Fenster, Sammelprüfung, Kommentare
- [ ] Architektur prüft in Revit: TGA-Modell (über ACC geteilt) verknüpft, Durchbruch mit Tab wählen → erscheint im Fenster, „✓ wie eingereicht“
- [ ] Anzeige „abgeglichen“ bei allen grün; ein Eintrag einer Firma erscheint bei den anderen innerhalb weniger Minuten
- [ ] Termine: Fristen je Rolle und Meilensteine gesetzt
- [ ] Ausgaben getestet: Excel, PDF-Prüfbericht, BCF, Durchbrüche als IFC
- [ ] Rückfluss nach Revit: DBK-Parameter an den eigenen Durchbrüchen gefüllt
