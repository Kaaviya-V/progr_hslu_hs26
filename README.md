# KOSTRA – vom Modell zur Kostenschätzung

Semesterprojekt im Modul *Digital Twin Programmieren* (HSLU, Digital Construction, HS26).

KOSTRA ist eine Web-Anwendung (Python, Streamlit). Sie liest Strassenmodelle im Format IFC 4.3 ein,
prüft sie und ordnet die Bauteile automatisch eBKP-T-Elementen zu. Daraus erzeugt sie eine
**Preisvorlage** (Excel), in der alle Mengen schon stehen. Wer die Anwendung benutzt, trägt nur noch
die Einheitspreise ein und lädt die Vorlage wieder hoch. KOSTRA berechnet die Kosten und erstellt
eine Kostenschätzung als Excel. **Jede Zahl lässt sich über die GUID auf das Bauteil zurückverfolgen.**

## Ablauf

1. **IFC einlesen:** Bauteile mit GUID, Klasse, Hierarchie, Bezeichnungen und Mengen
2. **Modell prüfen:** Pflichtangaben, Mengen, doppelte GUIDs, mögliche Duplikate
3. **Elemente zuordnen:** über Stichwörter, sonst über IFC-Typ oder IFC-Klasse. Ergebnis ist ein Mengenauszug je Element.
4. **Preisvorlage herunterladen:** eine Zeile je Element, IFC-Klasse und Typ, mit Mengen
5. **Ausgefüllte Vorlage hochladen:** prüfen, Bauteile den Positionen zuordnen, Kosten = Menge × Einheitspreis
6. **Exportieren:** Kostenschätzung als Excel, auf Wunsch IFC-Gesamtmodell

Fehler halten den Ablauf an, Hinweise nicht. Alle Meldungen lassen sich als Excel herunterladen.

## Installation

Benötigt wird Python 3.10 oder neuer (getestet unter Windows mit PowerShell).

```powershell
python -m venv myenv
myenv\Scripts\activate
pip install -r requirements.txt
```

## Bedienung

### Weboberfläche

```powershell
myenv\Scripts\activate
streamlit run main.py
```

Der Browser öffnet sich unter `http://localhost:8501`.

1. Links die IFC-Dateien hochladen, bei Bedarf auch eine eigene Zuordnung.
2. Im Tab «Preisvorlage» die Vorlage herunterladen. Wer dort eine frühere, ausgefüllte Vorlage hochlädt,
   erhält Preise und Mengenarten gleicher Positionen übernommen. Offene Positionen sind orange.
3. In Excel die gelben Felder ausfüllen: Einheitspreis, bei Bedarf Mengenart und Bezeichnung.
   Element, IFC-Klasse und Typ-Merkmal verbinden die Zeile mit den Bauteilen und bleiben unverändert.
4. Die ausgefüllte Vorlage im selben Tab hochladen.
5. Im Tab «Export» die Kostenschätzung und auf Wunsch das Gesamtmodell herunterladen.

Beenden mit **Ctrl+C** im Terminal.

### Ohne Weboberfläche (Terminal)

Die IFC-Dateien liegen dafür im Ordner `daten/`.

```powershell
python pipeline.py                      # schreibt daten/ausgabe/Preisvorlage.xlsx (überschreibt nie)
python pipeline.py <ausgefuellt.xlsx>   # prüft die Vorlage und zeigt das Total
python pipeline.py <ausgefuellt.xlsx> daten/ausgabe/gesamt.ifc   # speichert dazu das Gesamtmodell
```

## Eingabedaten

### IFC-Modelle

- IFC 4.3 (getestet mit Civil 3D 2026), ein oder mehrere Fachmodelle.
- Bezeichnungen und Mengen kommen bevorzugt aus den Property-Sets `GoBau_Struktur` und `GoBau_Menge`.
  Welche Property-Sets gelten, steht im Blatt «Einstellungen» der Zuordnung.
- **Ohne GoBau:** Fehlende Bezeichnungen werden aus der IFC-Hierarchie ergänzt (IfcRoadPart,
  IfcElementAssembly, Bauteilname). Fehlende Mengen werden aus der Geometrie berechnet und als Hinweis
  markiert. Siehe «Grenzen».

### Zuordnung (`config/zuordnung.xlsx`)

In allen Blättern stehen die Spaltenköpfe in Zeile 4.

| Blatt | Inhalt |
|---|---|
| Elemente | Stichwörter und IFC-Angaben (Klasse, Typ, Typobjekt), die zu einem Element führen |
| Typ-Schlüssel | Aus welchem Feld der Typ eines Bauteils gelesen wird |
| Mengenart | Vorschlag je Element oder IFC-Klasse: Stück, Länge, Fläche oder Volumen |
| Einstellungen | Property-Set und Property-Name für jedes Feld und jede Menge |

Das Blatt «Elemente» darf zwei **freiwillige** Spalten enthalten. Fehlen sie oder ist eine Zelle leer,
spielt die Angabe keine Rolle.

| Spalte | Angabe im IFC | Vergleich |
|---|---|---|
| `IFC-Typ (PredefinedType)` | `PredefinedType`, z.B. `PAVEMENT`; bei `USERDEFINED` der eigene Text | gleich |
| `IFC-Typobjekt` | Name des Typobjekts, z.B. «Randstein RN 15» | enthält («RN 15» genügt) |

Gross- und Kleinschreibung ist bei beiden egal. In einer Regel mit Stichwort schränken sie den Treffer
zusätzlich ein. Eine Regel ohne Stichwort gilt nur, wenn kein Stichwort trifft: zuerst die Regeln mit IFC-Typ
oder Typobjekt, zuletzt die Regeln nur mit IFC-Klasse. Welche Typen ein Modell im Ordner `daten/` enthält,
zeigt `python -m importers.ifc_reader`.

> **Wichtig – Lizenz:** eBKP-T-Codes und -Bezeichnungen gehören der CRB und sind lizenzpflichtig.
> Die echte `config/zuordnung.xlsx` ist deshalb nicht im Repository. Enthalten ist
> `config/zuordnung_beispiel.xlsx` mit Platzhaltern (X 1.1, X 1.2 …). Fehlt die echte Datei, nimmt KOSTRA
> das Beispiel und zeigt einen Hinweis. Für echte Codes eine eigene, lizenzierte Zuordnung in `config/`
> ablegen oder in der Weboberfläche hochladen.

Eine Preisvorlage passt nur zu der Zuordnung, mit der sie erzeugt wurde. Nach Änderungen an der echten
Zuordnung lässt sich das Beispiel neu erzeugen:

```powershell
python -m config.erstelle_beispiel
```

## Ergebnisse

- **Kostenschätzung (Excel)** mit den Blättern Zusammenfassung, Kosten je Element, Kosten je Position,
  Bauteilliste und Auffälligkeiten
- **Diagramm** der Kosten je Element in der Weboberfläche
- **Status je Bauteil:**

| Status | Bedeutung |
|---|---|
| Typ | eigene Position mit Preis |
| geschätzt | über die Rückfallposition des Elements (Position mit leerem Typ-Merkmal) |
| ohne Preis | Position ohne Einheitspreis oder keine passende Position |
| kein Element | weder Stichwort noch IFC-Angaben passen |

Fehlen Preise oder Mengen, wird das Total als unvollständig gekennzeichnet.

- **IFC-Gesamtmodell:** alle Fachmodelle unter einem IfcProject, die GUIDs der Bauteile bleiben unverändert.
  Jedes Bauteil trägt das Property-Set `Pset_KOSTRA` (Element, Position, Status, Menge, Einheitspreis, Kosten,
  Herkunft) und sein Element als IfcClassificationReference. Die Originalmodelle werden nie verändert.
  Wurde das Modell mit einer echten Zuordnung erzeugt, enthält es eBKP-T-Codes (Lizenz beachten).

## Projektstruktur

```
main.py                         Weboberfläche (Streamlit), nur Anzeige und Aufrufe
pipeline.py                     Ablauf: teil_1 (Schritte 1–4), teil_2 (Schritte 5–6)
config/zuordnung_beispiel.xlsx  Zuordnung mit Platzhaltern
config/erstelle_beispiel.py     erzeugt die Beispiel-Zuordnung
importers/ifc_reader.py         Bauteile, GUIDs, Hierarchie, Property-Sets, Mengen lesen
importers/sources.py            Ersatzquellen aus der IFC-Hierarchie (ohne GoBau)
importers/geometry.py           Mengen aus der Geometrie
importers/zuordnung_reader.py   Zuordnung lesen
validation/model_checks.py      Modell prüfen
validation/vorlage_checks.py    ausgefüllte Preisvorlage prüfen
mapping/element.py              Stufe 1: Bauteil → Element
mapping/position.py             Stufe 2: Typ-Merkmal, Positionen, Status
mapping/preisuebernahme.py      Preise aus einer früheren Vorlage übernehmen
calculation/costs.py            Mengen und Kosten je Position, Element und Hauptgruppe
export/preisvorlage.py          Preisvorlage schreiben und einlesen
export/excel_texte.py           Texte sicher nach Excel schreiben
export/excel_writer.py          Kostenschätzung und Auffälligkeiten als Excel
export/ifc_writer.py            IFC-Gesamtmodell mit Pset_KOSTRA
visualization/charts.py         Diagramm Kosten je Element
visualization/tabellen.py       Tabellen der Weboberfläche
referenz/                       Prototyp aus dem Konzept (wird nicht importiert)
tests/                          Vergleich mit den Sollwerten
daten/                          IFC-Modelle und Testdaten (nur lokal, nicht im Repository)
```

Dateien mit dem Präfix `Z_` sind eingefrorene frühere Stände und zeigen die Entwicklung. Version 1
arbeitete mit einer festen Preisliste statt einer Preisvorlage: `streamlit run Z_main_v1.py`.

## Tests

```powershell
python -m pytest tests -v
```

Die Tests vergleichen Elemente, Positionen, Mengen und Kosten mit den Sollwerten des Beispielprojekts
(9 Fachmodelle, 852 Bauteile). Toleranz: ±0.01 bei der Menge, ±1 CHF beim Total. Die Testdaten liegen
nur lokal. Fehlen sie, werden diese Tests übersprungen. Die Tests zu Ablauf und Preisübernahme arbeiten mit
erfundenen Daten und laufen immer.

## Grenzen

- **Mengen aus der Geometrie sind Näherungen.** Im Vergleich mit GoBau stimmt das Volumen zu 100 %.
  Die Grundrissfläche stimmt bei Schichten und Erdbau zu 90–96 %, die Länge (Hauptachse) bei
  80–85 % der Bauteile auf 2 % genau. Bei senkrechten Bauteilen wie Wänden ist die Fläche falsch,
  weil die Grundrissfläche statt der Ansichtsfläche verwendet wird.
- Die Geometrie-Berechnung ist langsam: Für 852 Bauteile ohne GoBau-Mengen dauert sie etwa 14 Minuten.
- Sind Stichwort-Regeln mit verschiedenen Elementen gleichwertig, meldet KOSTRA einen Konflikt und hält
  an. Die Regeln müssen dann in der Zuordnung korrigiert werden.
- Die Zuordnung ohne Stichwort (über IFC-Typ, Typobjekt oder IFC-Klasse) ist nur grob und wird als Hinweis gemeldet.
