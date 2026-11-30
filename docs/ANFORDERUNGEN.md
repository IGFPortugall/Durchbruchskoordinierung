# Anforderungen

Verbindliche Beschreibung, was die Durchbruchskoordinierung am Ende können muss – und was
bewusst nicht. Ergebnis der Abstimmung vom 30.11.2026 (Fragen Q1–Q40). Grundlage für den
[Fahrplan](FAHRPLAN.md); bei Widersprüchen gilt dieses Dokument.

---

## 1. Zweck und Grenzen

- Das Tool koordiniert **ausschließlich Durchbrüche und Schlitze** in Wänden und Decken
  zwischen den Planungsbeteiligten: anlegen, einreichen, prüfen, freigeben, kommentieren,
  dokumentieren. (Q1)
- **Nicht** enthalten: allgemeine Kollisionsprüfung (machen andere Programme), allgemeines
  Projektmanagement, E-Mail-Benachrichtigungen. (Q1, Q30, Q33)

## 2. Beteiligte und Wege

| Wer | Wie |
|---|---|
| Anfordernde Gewerke (TGA, Elektro, Labor …) | legen Durchbrüche in **Revit** mit eigenen Familien an und reichen sie ein (Q2) |
| Architektur, Bauherr u. a. mit eigenen Durchbrüchen | entweder über Revit oder als **Durchbruchs-IFC** im Viewer hochladen (Q2) |
| Beteiligte ohne Revit | arbeiten im **Viewer**: prüfen, freigeben, kommentieren, Modelle als IFC hochladen. Verschieben von Durchbrüchen ist im Viewer **nicht** möglich (Q3) |
| Beteiligte mit Revit | prüfen wahlweise im Viewer oder im Revit-Fenster „Durchbruchsprüfung“ – gleiche Daten |

**Andere CAD-Programme** (Q3, Q20):
- Phase 1 (jetzt): Durchbrüche aus Revit, alles andere über IFC und Viewer.
  Dazu ein Export „Durchbrüche als IFC (Provision for Void)“, den Archicad/Allplan einlesen können.
- Phase 2: Archicad-Anbindung (Python + Tapir: Durchbrüche lesen, Status zurückschreiben).
- Phase 3: Allplan-Anbindung (Python-API: lesen und Status; Anlegen erst nach Prototyp und
  geklärter Lizenz).

## 3. Plattformen

- **Revit 2026** mit **pyRevit** (Python-Skripte, kein C#-Add-in). Ältere Revit-Versionen
  werden nicht unterstützt. (Q9, Q10)
- **Viewer**: Chrome oder Edge am Computer. Keine Tablets, keine Handys. (Q9)
- Sprache: **nur Deutsch**; alle Texte zentral, damit Englisch nachrüstbar bleibt. (Q39)

## 4. Datenablage

- Gemeinsamer, **synchronisierter Ordner** (SharePoint/OneDrive), kein Server, keine
  Anmeldung. Wer arbeitet, wird beim Start gewählt (Name, Firma, Rolle). Grenze: Wer Zugang
  zum Ordner hat, kann technisch in jeder Rolle auftreten – Vertrauensbasis. (Q4)
- Das **Dateiformat ist die einzige Wahrheit**. Ein späterer Server wäre nur ein schnellerer
  Weg zu denselben Dateien; jedes Projekt lässt sich jederzeit als Ordner woanders
  weiterführen. Server erst nach dem Test. (Q13)
- Name, Firma und Rolle stehen in jedem Eintrag und erscheinen in Berichten; sie bleiben im
  Projektordner. (Q40)
- Projektabschluss: keine eigene Funktion – der Ordner ist das Archiv; zum Abschluss
  PDF-Bericht und Excel-Liste über alles erzeugen. (Q38)

## 5. Projekteinstellungen

- Im Viewer unter **„Projekt-Einstellungen“**. Ändern darf nur die Firma, die das Projekt
  angelegt hat; alle anderen sehen sie. (Q14)
- Je Rolle nur **Pflicht / Info / nicht beteiligt** – gilt für alle Durchbrüche, keine
  Regeln nach Bauteil, Brandwand oder Größe. Vorgabe beim Anlegen: Architektur und Tragwerk
  Pflicht, Bauherr Info; alles einstellbar. (Q5, Q14, Q25)
- **Toleranz** für „unverändert“: Standard 10 mm je Richtung (x, y, z) bzw. je Maß
  (Breite, Höhe, Tiefe), einstellbar. Eine Drehung zählt immer als geändert. (Q12, Q22)

## 6. Durchbrüche einreichen – Prüfrunden

- **Identität** eines Durchbruchs: Revit-Element-ID (bzw. UniqueId) oder IFC-GlobalId. (Q12)
- **Nummer**: Revit-Markierung, falls gesetzt, sonst die Revit-Element-ID. Bei IFC der
  IFC-Name, sonst die GlobalId. Die Nummer ändert sich nach dem ersten Einreichen nicht. (Q37)
- Aus Revit: **Stand = Name + 3D-Ansicht**; alles, was von den Koordinations-Familien dort
  sichtbar ist, gehört dazu.
- Aus dem Viewer: Hochlade-Dialog mit Wahl **„Modell hochladen“** oder **„Durchbrüche
  hochladen (Prüfrunde)“**; der Dialog sieht aus wie in Revit. Durchbrüche werden an
  `IfcOpeningElement` und „Provision for Void“ erkannt, zusätzlich Filter nach Typname. (Q11, Q24)
- **Jedes Einreichen bzw. Hochladen ist eine neue Prüfrunde**: „Runde n“ mit Datum und
  Namen der einreichenden Person, Name änderbar, **Frist optional**. (Q12, Q23)
- Abgleich mit der vorigen Runde:
  - gleiche Lage und Größe innerhalb der Toleranz → **unverändert**, Entscheidungen gelten weiter;
  - außerhalb der Toleranz → **geändert**, Prüfung beginnt neu;
  - neu → **neu**;
  - fehlt → einmal grau und durchgestrichen als **„entfällt“** mit letztem Status, nicht mehr
    prüfbar, Hinweis „n Durchbrüche entfallen in dieser Runde“; in der nächsten Runde ganz weg. (Q12, Q21)
- Eigentümer eines Durchbruchs ist die einreichende Firma. (Q12)

## 7. Prüfen

- Im Viewer und in der Revit-Leiste gleich: Liste mit Filtern (Für mich, Status, Stand/Runde,
  Geschoss, Suche), Detail mit Maßen, Status je Rolle, Verlauf (Chat).
- Entscheidungen: Freigeben, Ablehnen (mit Begründung), weitere Projekt-Status, Nachricht.
- **Sammelprüfung**: mehrere Durchbrüche per **Strg-Klick** in Liste oder 3D auswählen,
  „Alle im Filter auswählen“; unten „n ausgewählt“ mit Freigeben/Ablehnen/Status und
  gemeinsamem Kommentar. Jeder Durchbruch bekommt seine eigene Entscheidung, gespeichert in
  **einer** Datei. (Q28, Q29, Q31)
- „Für mich“ und Filter ersetzen Benachrichtigungen; keine E-Mails. (Q30)

## 8. Rückfluss nach Revit

- Shared-Parameter (Text, Gruppe „DBK“) an den Durchbruchsfamilien der einreichenden Firma,
  vom Werkzeug angelegt und bei jedem Einlesen gefüllt: (Q6, Q15, Q26, Q32)
  - `DBK_Status` – In Prüfung / Freigegeben / Abgelehnt / Zurückgestellt …
  - `DBK_Kommentar` – letzter Kommentar
  - `DBK_Datum` – Datum und Uhrzeit der letzten Entscheidung
  - `DBK_Entschieden_Rolle` – Rolle der maßgeblichen letzten Entscheidung
  - `DBK_Entschieden_Person` – Name (Firma) dazu
- Damit lässt sich in Revit nach Status filtern, einfärben und beschriften.

## 9. Ausgaben

- **PDF-Prüfbericht** für einen frei gewählten Filter (Stand, Runde, Status, Geschoss):
  Deckblatt mit Projekt, Datum und Zusammenfassung je Status; je Durchbruch eine halbe Seite
  mit Nummer, Ebene, Maßen, Wirt, Status je Rolle mit Datum und Kommentar, Verlauf, 3D-Bild
  und Grundriss-Ausschnitt. (Q7, Q16)
- **BCF 2.1** Export und Import. Export: je Durchbruch ein Thema mit Blickpunkt und allen
  Kommentaren. Import: Zuordnung über GlobalId/Element-ID; Kommentare in den Verlauf; Status
  nur bei eindeutigem Thema-Status und nach Bestätigung; nicht zuordenbare Themen werden
  aufgelistet. (Q7, Q17, Q27)
- **Excel-Liste** aus dem Viewer für den aktuellen Filter, je Durchbruch eine Zeile: Nummer,
  Stand/Runde, Ebene, Lage, Maße, Tiefe, UK/OK, Wirt, Firma, Gesamtstatus, Status je Rolle,
  letzter Kommentar, Datum. (Q7, Q18)
- **Durchbrüche als IFC** (Provision for Void, Status als eigener Eigenschaftssatz) für
  andere CAD-Programme. (Q20)

## 10. Modelle

- Revit-Modelle kommen **standardmäßig als IFC** und werden im Viewer in **Fragments**
  umgewandelt; FBX bleibt Option für sehr große Modelle oder Zwischenstände. (Q8, Q19)
- **Keine Größenbegrenzung**; Projekte mit 5.000 und mehr Durchbrüchen müssen gehen. (Q8)
- Ausrichten im Viewer (lokal, „für alle“ nur Eigentümer), auch über Punktpaare.
- 2D-Grundrisse und Schnitte aus Revit als Plan-Ebene.

## 11. Terminplan

- Eigener Bereich im Viewer, ähnlich MS Project (Balken über Kalenderwochen, Heute-Linie). (Q23)
- Vorgänge: **Prüfrunden** (automatisch beim Einreichen), **Prüfzeiträume je Rolle** mit
  Frist (automatisch unter jeder Runde), **Meilensteine** (frei, z. B. „Betonage EG“, mit
  Runden verknüpfbar → Verspätung sichtbar). Keine weiteren freien Vorgänge. (Q33)
- Fortschritt je Balken aus den Freigaben; überfällig = rot.
- **Keine Abhängigkeiten**, keine automatische Neuberechnung; Fristen und Meilensteine von
  Hand setzen/ziehen. (Q34)
- Fristen und Meilensteine dürfen **alle Beteiligten** setzen. (Q35)
- Ausgabe nur als **Excel**; kein Einlesen aus MS Project. (Q36)
- Klick auf einen Balken filtert die Durchbruchsliste auf diese Runde bzw. Rolle.

---

## Abgleich mit dem heutigen Stand (30.11.2026)

| Anforderung | Stand |
|---|---|
| Revit: Stand = 3D-Ansicht, Einreichen, Zurückziehen | vorhanden |
| Abgleich mit Toleranz (10 mm einstellbar) | **fehlt** – heute exakter Hash auf 5-mm-Raster |
| Jedes Einreichen = neue Runde, Name + Datum + Person, Frist | teilweise (Runde nur bei neuen/geänderten, Frist-Feld fehlt in der Oberfläche) |
| „Entfällt“ einmal anzeigen, dann weg | **fehlt** – heute sofort weg |
| Nummer = Markierung oder Element-ID | anpassen (heute Rolle-ID als Ersatz) |
| Durchbruchs-IFC hochladen als Prüfrunde | **fehlt** |
| Projekt-Einstellungen im Viewer, Rollen nur Pflicht/Info/nicht beteiligt | **fehlt** (heute Regeln in projekt.json) |
| Sammelprüfung per Strg-Klick | **fehlt** |
| Shared-Parameter zurück nach Revit | **fehlt** |
| PDF-Bericht, BCF Export/Import, Excel, Durchbruchs-IFC-Export | **fehlt** |
| IFC als Standard-Export aus Revit | umstellen (heute FBX Standard) |
| Terminplan | **fehlt** |
| Revit-Prüffenster | eigenes Fenster, mit Revit-Auswahl verbunden (auch Verknüpfungen), Lage-Abgleich |
