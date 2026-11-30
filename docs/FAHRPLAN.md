# Fahrplan

Was als Nächstes gebaut wird, in dieser Reihenfolge. Maßgeblich ist
[ANFORDERUNGEN.md](ANFORDERUNGEN.md) (Abstimmung vom 30.11.2026); jede Phase ist für sich
nutzbar und baut auf den früheren auf. Ziel von Phase 5–8 ist der **erste Test im Projekt**:
Durchbrüche aus Revit, alle anderen über IFC und Viewer, Ablage im SharePoint/OneDrive-Ordner.

---

## Erledigt (bis 26.11.2026)

- **Projektbezug je Revit-Modell** (im Modell gespeichert), Projektname änderbar, Warnung bei
  falschem Ordner.
- **Richtige Maße und Lage**: Volumenkörper statt Begrenzungsbox, „Gesamt …“-Parameter,
  gedrehte Box, Wirt-Vorrang Decke/Wand.
- **Stand = Name + 3D-Ansicht**, Einreichen als Momentaufnahme, Stand zurückziehen.
- **Reiter „Ansichten“**: 3D-Modelle (FBX/IFC, Verknüpfungen einzeln) und 2D-Pläne mit Lage.
- **Viewer**: Seitenleiste, Plan-Ebene, benannte Schnitte, Messen, Röntgen, automatische
  Beschriftung, Box 2 m um die Auswahl, Ausrichten mit Punktpaaren, FBX zusammengelegt und
  kompakt abgelegt (`.dbkg`).
- **Revit-Fenster „Durchbruchsprüfung“**: eigenes Fenster, Chat wie im Viewer, mit der Revit-Auswahl verbunden
  (auch in Verknüpfungen/ACC), Lage-Abgleich „gleicher Stand?“.

---

## Phase 5 – Prüfrunden nach den Anforderungen (Kern) ✓ (gebaut)

Änderungen am gemeinsamen Kern (Python und JavaScript gleich, mit Abgleichstests).

- **Toleranz-Abgleich**: unverändert, wenn Lage und Größe je Richtung bzw. Maß innerhalb der
  Projekt-Toleranz liegen (Standard 10 mm); Drehung = geändert. Ersetzt den heutigen
  exakten Geometrie-Hash als Kriterium. (§5, §6)
- **Jedes Einreichen = neue Runde** „Runde n“ mit Datum, einreichender Person, änderbarem
  Namen und optionaler **Frist** – auch wenn nichts neu oder geändert ist. (§6)
- **„Entfällt“**: fehlende Durchbrüche eine Runde lang grau mit letztem Status und Hinweis,
  dann weg. (§6)
- **Nummer** = Revit-Markierung, sonst Element-ID (IFC: Name, sonst GlobalId), danach fest. (§6)
- **Prüfpflicht nur je Rolle** (Pflicht / Info / nicht beteiligt) statt Regeln; bestehende
  Projekte werden übernommen. (§5)
- **Projekt-Einstellungen im Viewer**: Rollen, Prüfpflicht, Status, Toleranz; ändern darf nur
  die anlegende Firma. (§5)

## Phase 6 – Prüfen im Alltag ✓ (gebaut)

- **Sammelprüfung** per Strg-Klick in Liste und 3D, „Alle im Filter auswählen“, „n ausgewählt“
  mit Freigeben/Ablehnen/Status und gemeinsamem Kommentar; eine Datei für viele
  Entscheidungen. Im Viewer und in der Revit-Leiste. (§7)
- **Rückfluss nach Revit**: Shared-Parameter `DBK_Status`, `DBK_Kommentar`, `DBK_Datum`,
  `DBK_Entschieden_Rolle`, `DBK_Entschieden_Person` anlegen und bei jedem Einlesen füllen. (§8)
- Fristen sichtbar: überfällige Durchbrüche rot in Liste und Leiste. (§6)

## Phase 7 – IFC-Weg für alle ohne Revit-Durchbrüche ✓ (gebaut)

- **Revit-Modelle standardmäßig als IFC** (Viewer wandelt in Fragments), FBX als Option;
  Verknüpfungen weiter als FBX. (§10)
- **Hochlade-Dialog** im Viewer: „Modell hochladen“ oder „Durchbrüche hochladen
  (Prüfrunde)“, gleiche Optik wie in Revit; Durchbrüche aus `IfcOpeningElement` und
  „Provision for Void“, Filter nach Typname. (§6)
- **Durchbrüche als IFC exportieren** (Provision for Void, Status als Eigenschaftssatz) für
  Archicad/Allplan. (§9)

## Phase 8 – Ausgaben ✓ (gebaut)

- **Excel-Liste** für den aktuellen Filter. (§9)
- **PDF-Prüfbericht**: Deckblatt mit Zusammenfassung, je Durchbruch eine halbe Seite mit
  Daten, Verlauf, 3D-Bild und Grundriss-Ausschnitt. (§9)
- **BCF 2.1** Export und Import (Kommentare, Status nach Bestätigung). (§9)

## Phase 9 – Terminplan ✓ (gebaut)

- Bereich im Viewer: Prüfrunden, Prüfzeiträume je Rolle mit Frist, Meilensteine, Heute-Linie,
  Fortschritt aus Freigaben, überfällig rot; keine Abhängigkeiten; alle dürfen Fristen und
  Meilensteine setzen; Klick filtert die Liste; Excel-Export. (§11)

## Phase 10 – Test im Projekt über SharePoint (vorbereitet)

- ✓ Anleitung [SHAREPOINT.md](SHAREPOINT.md): Bibliothek synchronisieren, Ordner wählen, Gastzugriff für externe Firmen.
- ✓ Anzeige „zuletzt abgeglichen“ und Hinweis auf noch nicht synchronisierte Einträge (Lücken in der
  fortlaufenden Nummer je Firma) – im Viewer und in der Revit-Leiste.
- Offen: erster Projekttest mit Revit-Durchbrüchen, IFC-Modellen der anderen und Prüfung im Viewer
  (Checkliste in SHAREPOINT.md).

## Phase 11 – Archicad

- Python + Tapir: Durchbrüche lesen, Status in Eigenschaft schreiben, Abgleich über den
  Projektordner; neue Durchbrüche als Platzhalter („Öffnungen aus Auswahl erstellen“). (§2)

## Phase 12 – Allplan

- Python-API: Durchbrüche lesen und Status schreiben; Anlegen erst nach Prototyp und
  geklärter Lizenz für die Weitergabe. (§2)

---

## Später / offen

- Schnitte „für alle speichern“.
- Server als schnellerer Zugang zu denselben Dateien (nach dem Test). (§4)
- Englische Oberfläche (Texte sind zentral gesammelt). (§3)
