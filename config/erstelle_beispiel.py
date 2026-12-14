"""Erzeugt config/zuordnung_beispiel.xlsx aus config/zuordnung.xlsx, ohne eBKP-T-Inhalte.

Die echte Zuordnung enthaelt eBKP-T-Codes und -Bezeichnungen (Lizenz CRB) und bleibt lokal.
Im Beispiel sind sie durch Platzhalter ersetzt («X 1.1», «Platzhalter 1»). Stichwoerter,
IFC-Klassen, Suchmuster, Mengenarten und Einstellungen bleiben, das Programm ordnet also gleich zu.

Sicherheit: Die Datei wird neu aufgebaut und uebernimmt nur die unten aufgezaehlten Spalten.
Freitexte (Hinweis, Bemerkung, Beispiel) bleiben leer, weil auch darin Codes stehen koennen.
Gespeichert wird erst, wenn die Kontrolle keinen Original-Code mehr findet.

Im Terminal (nach jeder Aenderung an zuordnung.xlsx): python -m config.erstelle_beispiel
"""

import re

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from importers.zuordnung_reader import BEISPIEL_DATEI, BLAETTER, ERSTE_DATENZEILE, KOPFZEILE, ZUORDNUNG_DATEI

KOPF_ZEILE_EXCEL = KOPFZEILE + 1        # Excel zaehlt ab 1

# Diese Spalten werden unveraendert uebernommen, «Element» und «Bezeichnung» ersetzt, alle anderen geleert
UEBERNEHMEN = {
    "Elemente": ["Stichwort 1", "Stichwort 2 (optional)", "IFC-Klasse (optional)",
                 "IFC-Typ (PredefinedType)", "IFC-Typobjekt"],
    "Typ-Schlüssel": ["IFC-Klasse", "Felder", "Modus", "Suchmuster (Regex)"],
    "Mengenart": ["IFC-Klasse", "Mengenart"],
    "Einstellungen": ["Feld", "Property-Set", "Property-Name", "Einheit"],
}

TITEL = {
    "Elemente": "Beispiel: Stichwörter und IFC-Klassen → Element (Platzhalter)",
    "Typ-Schlüssel": "Beispiel: aus welchem Feld der Typ gelesen wird",
    "Mengenart": "Beispiel: Vorschlag der Mengenart",
    "Einstellungen": "Wo die Werte im IFC stehen",
}


def _enthaelt_code(text, code):
    """True, wenn der Code als eigenes Wort im Text steht (nicht als Teil eines laengeren Worts)."""
    muster = r"(?<!\w)" + r"\s*".join(re.escape(teil) for teil in code.split()) + r"(?![\w.]*\d)"
    return re.search(muster, text, flags=re.IGNORECASE) is not None


def baue_beispiel(original):
    """Baut die Beispiel-Mappe aus der geoeffneten Original-Mappe. Gibt (mappe, codes) zurueck."""
    codes = {}         # Original-Code -> Nummer, in allen Blaettern dieselbe

    def nummer(code):
        return codes.setdefault(" ".join(str(code).split()), len(codes) + 1)

    mappe = Workbook()
    mappe.remove(mappe.active)
    for name in BLAETTER:
        quelle, blatt = original[name], mappe.create_sheet(name)
        blatt["A1"] = TITEL[name]
        blatt["A1"].font = Font(bold=True, size=14)
        blatt["A2"] = "Platzhalter statt eBKP-T-Codes. Für echte Kosten eine eigene, lizenzierte Zuordnung verwenden."

        koepfe = [zelle.value for zelle in quelle[KOPF_ZEILE_EXCEL]]
        for spalte, kopf in enumerate(koepfe, start=1):
            zelle = blatt.cell(KOPF_ZEILE_EXCEL, spalte, kopf)
            zelle.font = Font(bold=True, color="FFFFFF")
            zelle.fill = PatternFill("solid", fgColor="0F5257")
            blatt.column_dimensions[zelle.column_letter].width = 30

        for zeile in range(ERSTE_DATENZEILE, quelle.max_row + 1):
            werte = {kopf: quelle.cell(zeile, spalte).value for spalte, kopf in enumerate(koepfe, start=1)}
            code = werte.get("Element")
            if name != "Einstellungen" and not code:
                continue                                  # Leerzeile oder Zwischentitel
            for spalte, kopf in enumerate(koepfe, start=1):
                wert = None
                if kopf in UEBERNEHMEN[name]:
                    wert = werte[kopf]
                elif kopf == "Element":
                    wert = code if code == "*" else f"X 1.{nummer(code)}"     # «*» heisst «alle»
                elif kopf == "Bezeichnung":
                    wert = f"Platzhalter {nummer(code)}"
                blatt.cell(zeile, spalte).value = wert
    return mappe, list(codes)


def finde_codes(mappe, codes):
    """Kontrolle: alle Zellen, in denen noch ein Original-Code steht, als «Blatt!Zelle»."""
    return [f"{blatt.title}!{zelle.coordinate}" for blatt in mappe for zeile in blatt.iter_rows() for zelle in zeile
            if isinstance(zelle.value, str) and any(_enthaelt_code(zelle.value, code) for code in codes)]


if __name__ == "__main__":
    if not ZUORDNUNG_DATEI.exists():
        raise SystemExit("config/zuordnung.xlsx fehlt, ohne Original kann kein Beispiel erzeugt werden.")
    mappe, codes = baue_beispiel(load_workbook(ZUORDNUNG_DATEI, data_only=True))
    funde = finde_codes(mappe, codes)
    if funde:
        raise SystemExit(f"Nicht gespeichert, es stehen noch Codes in: {', '.join(funde)}")
    mappe.save(BEISPIEL_DATEI)
    print(f"Gespeichert: {BEISPIEL_DATEI} ({len(codes)} Codes ersetzt, 0 gefunden)")
