# Durchbruchskoordinierung

Architektur, Tragwerksplanung und TGA/ELT/Labor-Planer stimmen Durchbrüche (und andere Bauteile)
miteinander ab, kommentieren und geben sie frei – in Revit (pyRevit) oder im Browser.
Ohne zentralen Server: jede Partei schreibt ihre Daten in einen gemeinsamen Ordner.

- Konzept: [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md)
- Datenformat: [docs/DATENFORMAT.md](docs/DATENFORMAT.md)
- Projektordner über SharePoint/OneDrive, Gäste, erster Projekttest: [docs/SHAREPOINT.md](docs/SHAREPOINT.md)

## Aufbau

| Ordner | Inhalt |
|---|---|
| `src/dbk_core/` | Kern: Ereignisse lesen/schreiben, Pflicht-Regeln, Status-Berechnung. Python 2.7 (IronPython/pyRevit) und 3.x |
| `tests/` | Tests für den Kern |
| `web/` | Web-App mit 3D-/Grundriss-Viewer (That Open Components 3.6), ohne Build-Schritt |
| `web/app/kern.js` | Statuslogik in JavaScript – wird gegen die Python-Version geprüft (`web/test/`) |
| `werkzeuge/` | Entwicklungs-Server, Demo-Daten |

## Web-App ausprobieren

```powershell
py werkzeuge/demo_erzeugen.py
```

```powershell
py werkzeuge/devserver.py --projekt testdaten/demo
```

Dann <http://127.0.0.1:8765/> öffnen. Die Demo nutzt das Schulmodell aus den That-Open-Beispielen
und acht Beispiel-Durchbrüche.

Ohne Entwicklungs-Server fragt die App nach dem Projektordner (Chrome/Edge, File System Access API).
Dafür muss `web/` über `https://` oder `localhost` ausgeliefert werden – `file://` funktioniert nicht.

Bedienung:
- **3D / Grundriss / Termine** oben umschalten; Auswahl und Ausschnitt bleiben erhalten.
- **Termine** (Terminplan): je Prüfrunde ein Balken vom Einreichen bis zur Frist (grün gefüllt = Anteil freigegeben),
  darunter je Pflichtrolle ihr Prüfzeitraum (blau = Anteil entschieden), Meilensteine als Rauten, rote Heute-Linie.
  Überfällige Balken rot umrandet. Fristen der Runde und **eigene Fristen je Rolle** direkt im Datumsfeld setzen,
  **+ Meilenstein** bzw. Klick auf eine Raute zum Ändern – das darf jede Rolle. Klick auf Runde oder Rolle filtert
  die Liste rechts (z. B. „noch offen für Tragwerk“). Maßstab Tage/Wochen/Monate, **Excel**-Export.
  „Überfällig“ gilt je Pflichtrolle: deren Frist (sonst die der Runde) ist vorbei und sie hat noch nicht entschieden.
- **Geschoss** wählen: im 3D werden höhere Geschosse ausgeblendet, im Grundriss wird 1,00 m über OKFF geschnitten.
- **Klick auf einen Durchbruch** (Liste oder Modell): Schnittbox mit **2 m** Abstand darum (abschaltbar unter „Schnitte“).
- **Seitenleiste links mit drei Reitern** (der zuletzt gewählte bleibt gemerkt):
  - **Modelle** – Modelle und Pläne (2D), je mit dem Auge schaltbar; „+ Modell laden“.
  - **Prüflauf** – je Prüflauf (= Stand) ein Block: ein-/ausblenden, zurückziehen (↶), Zahlen je Status, die letzten
    Runden mit Frist (überfällig rot) und die **Farben dieses Prüflaufs**: *nach Status* oder *eigene Farben* – eine
    Farbe je Art (Familie bzw. IFC-Typ, z. B. Durchbruch, Kernbohrung) per Farbwähler; die Legende unten zeigt sie an,
    Entfallene bleiben grau (gilt im eigenen Browser).
    **+ Prüflauf** legt einen neuen, leeren Block an; die IFC mit den Durchbrüchen dann in den Block ziehen (oder direkt
    auf „+ Prüflauf“). Jede weitere IFC im selben Block = neue Runde. Prüfläufe aus Revit entstehen beim „Einreichen“.
  - **Werkzeuge** – Schnitte, Messen, Röntgen (siehe unten).
- **Werkzeuge** (Reiter „Werkzeuge“):
  - **Schnitte** – „+ Schnitt“ (auf eine Fläche klicken, Ebene am Pfeil ziehen) oder „+ Box“. Jeder Schnitt hat
    einen Namen (Doppelklick: umbenennen), Box-Seiten per Regler, Ebene umdrehbar. Oben im Auswahlfeld
    zwischen den Schnitten **umschalten**; es ist immer höchstens einer aktiv.
  - **Röntgen** – Modelle blass, Durchbrüche bleiben voll sichtbar (auch im Menü „Ansicht ⚙“).
  - **Messen** – zwei Punkte anklicken (rastet auf Ecken ein): Strecke, waagerecht und senkrecht.
    Weiter messen bis Esc; „Messen“ erneut klicken löscht die Messungen.
- **Beschriftung** (Ansicht ⚙ › Darstellung): *Automatisch* zeigt Nummer · Größe für die Auswahl, unter der Maus
  und in Nahsicht – ohne Überdeckung; *Alle* oder *Aus* wählbar.
- **Projekt ⚙** (oben): Projektname, Rollen mit Prüfpflicht (Pflicht / Info / nicht beteiligt – gilt für
  alle Durchbrüche), weitere Status und die Toleranz für „unverändert“ (Standard 10 mm). Ändern darf nur die
  Firma, die das Projekt angelegt hat.
- **Prüfrunden**: Jedes Einreichen ist eine neue Runde („Runde n“, Frist optional). Durchbrüche, die innerhalb
  der Toleranz liegen, bleiben geprüft; fehlende erscheinen eine Runde lang grau als „entfällt“. Ist die Frist
  vorbei und noch nicht entschieden, steht „überfällig“ (rot) am Durchbruch.
- **Sammelprüfung**: Strg-Klick in Liste oder 3D wählt mehrere Durchbrüche; rechts „n ausgewählt“ mit Alle
  freigeben / Alle ablehnen / weitere Status / Kommentar senden. Jeder bekommt seine eigene Entscheidung.
- **Modelle und Stände** (Reiter „Modelle“ bzw. „Prüflauf“): je mit dem Auge schaltbar.
  Je Stand zeigen farbige Zahlen, wie viele in Prüfung, abgelehnt oder frei sind (Klick filtert).
  ⌖ am Modell: Kategorien, „bei mir nicht laden“ und **Ausrichten**: am genauesten **mit Punkten** – denselben
  Punkt (Gebäudeecke, Achsschnitt) erst im Modell, dann im Referenzmodell anklicken (rastet auf Ecken ein),
  zweites Punktpaar für die Drehung. Zahlen/Regler für Feinkorrekturen. Gilt zunächst nur im eigenen Browser;
  der Eigentümer des Modells kann die Lage **für alle speichern**.
- Große FBX aus Revit: Teile gleicher Kategorie und Farbe werden beim Laden zusammengelegt
  (Zehntausende Bauteile → wenige Dutzend Körper); angeklickte Bauteile zeigen trotzdem ihre Revit-Eigenschaften.
  Beim ersten Öffnen legt der Viewer daneben eine kompakte Fassung `<Hash>.dbkg` ab (etwa ein Zehntel der
  Größe); alle späteren Öffnungen laden in Sekunden.
- **+ Modell laden** (Reiter „Modelle“) bzw. **+ Prüflauf** (Reiter „Prüflauf“): IFC oder FBX anklicken oder hineinziehen.
  Bei IFC fragt der Viewer: **Modell hochladen** (liegt danach für alle im Projektordner) oder
  **Durchbrüche hochladen (Prüfrunde)** – für alle ohne Revit-Werkzeug (Archicad, Allplan, …): Öffnungen
  (`IfcOpeningElement` ohne Tür/Fenster) und Platzhalter (`IfcBuildingElementProxy`, „Provision for Void“), gruppiert
  nach Typ zum An-/Abwählen; Kürzel, Stand, Rundenname und Frist wählbar. Vorschau zeigt neu / geändert / unverändert
  (Toleranz) / entfallen. Gleicher Stand und gleiches Kürzel bei der nächsten Datei = Folgerunde.
- **Ausgabe / BCF** (oben) – für den Listenfilter oder alle sichtbaren Prüfläufe:
  - **Excel-Liste**: eine Zeile je Durchbruch (Maße, Lage, Status farbig, Entscheidung je Rolle, Frist, Kommentar), mit Filter.
  - **PDF-Prüfbericht**: Deckblatt (Kennzahlen, je Rolle, je Stand, überfällige), je Durchbruch eine halbe Seite mit
    Daten, Verlauf, 3D-Bild (Box 2 m) und Grundriss-Ausschnitt. Bilder abschaltbar; etwa 1 s je Durchbruch.
  - **BCF 2.1**: je Durchbruch ein Thema (Status, Beschreibung, Verlauf als Kommentare, Blickpunkt, Bild, Frist).
  - **BCF einlesen**: Themen werden über die DBK-ID, die Themen-ID, die IFC-GUID oder die Nummer zugeordnet; neue
    Kommentare werden übernommen (mit Autor und Datum), geänderte Status nur, wenn Sie sie anhaken – als Ihre Entscheidung.
- Durchbrüche als **IFC4** („Provision for Void“, Maße in `Pset_ProvisionForVoid`, Prüfstand im
  Eigenschaftssatz `DBK_Pruefung`: Status, Kommentar, Datum, Rolle, Person, Stand, Runde, Frist) – zum Einlesen in
  Archicad, Allplan & Co. Feste GlobalIds: dieselben Durchbrüche behalten bei jedem Export ihre ID.
- Rechts die Durchbruch-Liste (Standard: „Wartet auf mich“), darunter Details mit Freigaben, Verlauf und Chat.
- Neue Einträge anderer Parteien erscheinen automatisch (alle 5 Sekunden). Oben rechts zeigt **● abgeglichen**
  den letzten Abgleich; gelb „unterwegs“ = Einträge einer Firma noch nicht synchronisiert (Lücke in ihrer
  fortlaufenden Nummer), rot = Ordner nicht erreichbar. Klick zeigt die Details je Firma.

## Revit (pyRevit-Reiter „DBK“)

Die Erweiterung liegt in `pyrevit/DBK.extension`; der Ordner `pyrevit` ist in pyRevit als Suchpfad eingetragen.

Zwei Knöpfe:

- **Durchbruchsprüfung** – eigenes Fenster neben Revit (auch auf dem zweiten Bildschirm): links Suche, Filter
  („Wartet auf mich“, Status, Stand) und Liste, rechts Detail mit Maßen, Freigaben je Rolle, **Freigeben/Ablehnen/
  weitere Status** und der Verlauf als **Chat wie im Viewer** (eigene Nachrichten rechts, Strg+Enter sendet).
  Neue Einträge der anderen erscheinen alle 5 Sekunden. Schreibt dieselben Ereignisse wie der Viewer.
  - **Mit Revit verbunden**: Einen Durchbruch in Revit wählen – im eigenen Modell oder in einer Verknüpfung
    (mit Tab, z. B. das über ACC/Collaboration geteilte TGA-Modell im Architekturmodell) – zeigt ihn im Fenster;
    mehrere gewählte Durchbrüche = Sammelprüfung. Umgekehrt markiert ein Klick in der Liste ihn in Revit.
  - **Gleicher Stand?** Gefunden wird über die Revit-UniqueId. Das Fenster vergleicht die Lage im Modell mit der
    Einreichung: ✓ wie eingereicht (innerhalb der Projekt-Toleranz) · ⚠ weicht ab (das Modell bzw. die Verknüpfung
    ist ein anderer Stand – geprüft wird immer die Einreichung) · ✗ nicht gefunden.
  - „In Revit markieren“ (zoomt hin), „3D-Ausschnitt“, „Grundriss-Ausschnitt“; „überfällig“ je Rolle rot.
- **Durchbruchskoordination** – das Fenster bleibt neben Revit offen. Reiter in der Reihenfolge des Ablaufs:

| Reiter | Was passiert |
|---|---|
| **Projekt** | Projektordner wählen – damit ist das Projekt bestimmt (legt bei Bedarf ein neues an). Dazu Name, Firma, Rolle, Modellkürzel. Einmal je Revit-Modell – die Zuordnung steht danach im Modell, jedes Fenster zeigt das Projekt an. Geschosse ermittelt das Werkzeug aus den Ebenen |
| **Ansichten** | Was im Viewer zu sehen ist. **3D**: je Zeile eine 3D-Ansicht, Name im Viewer, Format (**IFC** Standard, mit Eigenschaften / FBX schnell), Verknüpfungen (*Modell + Verknüpfungen einzeln* – das eigene Modell im gewählten Format, Verknüpfungen immer als FBX; *Alles in einem Modell* – nur FBX; *Nur dieses Modell*). **2D**: Grundrisse und Schnitte mit allen Beschriftungen als Bild – im Viewer passgenau über dem Modell. Unveränderte Ansichten werden übersprungen |
| **Durchbrüche** (TGA, ELT, Labor) | Links: welche Familien/Typen Durchbrüche sind. Rechts: ein **Stand** = Name + **3D-Ansicht** (z. B. „EG Rohbau“). Was von diesen Familien in der Ansicht sichtbar ist, gehört dazu – je Durchbruch markiert als neu, geändert, unverändert, entfällt. „Ansicht anlegen“ erzeugt „DBK Stand – Name“ |
| **Einreichen** | Den ganzen Stand als Momentaufnahme einreichen: Neues und Geändertes geht in die Prüfung, Unverändertes bleibt mit seinen Entscheidungen, was fehlt, fällt heraus. „Stand zurückziehen“ entfernt ihn für alle. Im Viewer lässt sich jeder Stand einzeln ein-/ausblenden und (von der eigenen Firma) zurückziehen |

Oben: **Nächster Hinweis**, **In Revit zeigen**, **Viewer öffnen**. Prüfen, Kommentieren und Freigeben passieren im Viewer oder im Fenster **Durchbruchsprüfung**.

**Closed BIM** (Abschnitt im Reiter DBK) – Prüfen durch die Architektur direkt in Revit, ohne Viewer:

Drei Knöpfe, jeder mit eigenem Fenster:
- **Ablauf** – die vier Schritte mit dem Stand (3D-Ansicht, gefundene S&D-Modelle, Sicherungsordner); jeder Schritt
  startbar.
- **S&D-Modell exportieren** – oben die Wahl *S&D-Modell der Architektur aktualisieren* (Normalfall) oder *Neue
  Revit-Datei erstellen* (nur beim ersten Mal); darunter 3D-Ansicht, S&D-Modell bzw. Speicherort, Sicherungsordner;
  **Vorschau** und Ergebnis im selben Fenster.
- **Unstimmigkeiten anzeigen** – Freigaben und Kommentare der Architektur **zu uns holen**, ohne das S&D-Modell zu
  ändern (es muss nicht geöffnet sein, die Verknüpfung reicht): freies Fenster neben Revit, oben 3D-Ansicht und
  S&D-Modell, **Verknüpfung neu laden** (letzter synchronisierter Stand), Liste mit Filtern, **In Revit markieren**
  (zoomt hin, Fenster bleibt offen), **Übernehmen**. Gleich für HLS, ELT …: vorgeschlagen wird das S&D-Modell, dessen
  Durchbrüche aus dem offenen Modell stammen.

Jedes Fachmodell (HLS, ELT, …) hat sein eigenes S&D-Modell; alle nutzen dasselbe Werkzeug. Das Werkzeug fragt
nach unserer 3D-Ansicht und dem passenden S&D-Modell (zeigt, wie viele Durchbrüche daraus aus dem offenen Modell
stammen).

1. **S&D-Modell erstellen** (*S&D-Modell exportieren › Neue Revit-Datei erstellen*, nur einmal): 3D-Ansicht wählen, in der nur unsere Durchbrüche (Allgemeines Modell) sichtbar
   sind. Das Werkzeug legt ein neues Revit-Projekt an – nur diese Durchbrüche mit ihren Ebenen, an exakt derselben
   Stelle (gleiche interne und gemeinsame Koordinaten), je Ebene ein Grundriss, eine 3D-Ansicht „S&D 3D“ und die
   Bauteilliste „S&D Liste“. Parameter je Durchbruch:
   - `DBK_ARC_Freigabe` (Ja/Nein; leer = noch nicht geprüft) und `DBK_ARC_Kommentar` – füllt die Architektur
   - `DBK_Aenderung` – von uns: Neu / Geändert: Lage … mm, Größe, Typ – bitte erneut prüfen / unverändert
   - `DBK_ID` – Kennung unseres Originals (nicht ändern)

   Alle DBK-Parameter liegen in der Gruppe **Abhängigkeiten** (früher unter „Daten“ angelegte verschiebt das
   nächste Aktualisieren).

   Die Datei einmal in ACC ablegen (z. B. Ordner „Schlitz & Durchbrüche“) – danach bekommt sie nur noch neue
   Versionen über „S&D-Modell der Architektur aktualisieren“, nie einen neuen Namen.
2. Die Architektur öffnet die Datei und hakt `DBK_ARC_Freigabe` an, schreibt Kommentare.
3. **Unstimmigkeiten anzeigen**: das S&D-Modell ist bei uns verknüpft – am besten über **Collaboration** (verbrauchtes
   Paket; bleibt geladen, auch wenn das S&D-Modell selbst geöffnet ist) – oder in Revit geöffnet. Zuordnung über `DBK_ID`
   (sonst über die Lage). „✓ synchron“ heißt: Lage, Größe, Typ gleich **und** Freigabe/Kommentar der Architektur
   schon bei uns. Sonst steht da z. B. „Lage 120 mm · neu von ARC: Freigabe“. Filter: Handlungsbedarf, neu von der
   Architektur, Geometrie weicht ab, freigegeben, nicht freigegeben, noch nicht geprüft. **Übernehmen** schreibt
   `DBK_ARC_Freigabe` und `DBK_ARC_Kommentar` an unsere Durchbrüche (wahlweise nur bei passender Lage und Größe).
4. **S&D-Modell der Architektur aktualisieren** (*S&D-Modell exportieren*): das S&D-Modell aus ACC **zusätzlich in Revit öffnen**, zurück ins eigene Modell, Knopf.
   Das Werkzeug übernimmt erst Freigaben und Kommentare in unser Modell und ändert dann im geöffneten S&D-Modell
   **nur, was sich geändert hat**: geänderte Durchbrüche ersetzen („Geändert … – bitte erneut prüfen“, Freigabe
   leer, Kommentar bleibt), neue hinzufügen („Neu“), fehlende eine Runde lang „Entfällt“, danach löschen. Alles
   andere bleibt unangetastet. Elemente, die gerade jemand anderes bearbeitet, lässt es aus und nennt den
   Bearbeiter. **Speichern bzw. synchronisieren machst du selbst** – in ACC entsteht so die nächste Version
   derselben Datei. Die Datei im Cloud-Ordner fasst das Werkzeug nie direkt an.
   - **Vorschau** vorher: was übernommen, ersetzt, hinzugefügt, als „Entfällt“ markiert wird – oder „nichts
     zurückzuspielen“. Ausgecheckt werden nur Elemente, die sich wirklich ändern (in beiden Modellen).
   - **Sicherung** vor jeder Änderung, in einem einmal gewählten Ordner, je Lauf ein Unterordner
     `<S&D-Modell>\<Datum_Uhrzeit>`: Excel-Liste (Nummer, DBK_ID, Familie, Typ, Freigabe, Kommentar, Änderung,
     Lage, Drehung, Maße, Ebenen, Bearbeiter, IDs), JSON mit allen Exemplar-Parametern zum Wiederherstellen und
     ein PDF (Bauteilliste, 3D-Ansicht, Grundrisse).

**Prüfstatus in Revit**: Beim Einlesen schreibt das Werkzeug an die eigenen Durchbrüche die Shared-Parameter
`DBK_Status`, `DBK_Kommentar`, `DBK_Datum`, `DBK_Entschieden_Rolle` und `DBK_Entschieden_Person`
(Gruppe „DBK“, feste GUIDs, beim ersten Mal automatisch angelegt) – zum Filtern, Einfärben und Beschriften.

Grundsatz: Was in der Exportansicht sichtbar ist, geht raus. Die Durchbruch-Familien werden standardmäßig
weggelassen (abschaltbar) – sie kommen als Stände mit Prüfstatus über „Einreichen“.

## Tests

```powershell
cd tests; py -m unittest -v
```

Die Tests laufen unter CPython 3 und unter IronPython 2.7 in Revit (pyRevit).
Abgleich Python ↔ JavaScript: Entwicklungs-Server starten und <http://127.0.0.1:8765/test/> öffnen.

## Stand

- [x] Kern (Python), Datenformat, Tests
- [x] Web-App: Modelle laden, Durchbrüche nach Status, 3D/Grundriss, Geschosse, Schnitte, Freigeben/Ablehnen, Chat
- [x] Web-App: Seitenleiste Modelle/Stände, Modell ausrichten, IFC/FBX im Browser hochladen
- [x] pyRevit: Durchbruchskoordination (Projekt, Ansichten 3D/2D, Durchbrüche, Stände, Einreichen)
- [x] Plan-Ebene: Grundrisse/Schnitte aus Revit als Bild mit Lage
- [ ] pyRevit: Parameter-Sync (Status zurück nach Revit)
- [ ] Verwaltungs-Seite (Rollen, Status, Pflicht-Matrix)
- [ ] Berichte (PDF-Verlauf, BCF)
