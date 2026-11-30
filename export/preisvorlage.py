"""Preisvorlage (Excel) schreiben: eine Zeile je Position, Mengen ausgefuellt, Einheitspreis leer.

Der Nutzer traegt nur die gelben Felder ein (Einheitspreis, bei Bedarf Mengenart und Bezeichnung)
und laedt die Datei wieder hoch. Menge, Einheit, Kosten und Total sind Excel-Formeln,
damit der Nutzer schon in Excel sieht, was herauskommt.
Die Positionen selbst bestimmt mapping/position.py (positionen_vorschlagen).
"""

import io
import math
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from export.excel_texte import als_text, ohne_steuerzeichen

# Spalten im Blatt «Positionen»: (Spaltenkopf in Excel, Spalte der Positionstabelle, Breite).
# Spalten ohne Positionsspalte (None) werden mit Formeln oder leer gefuellt.
SPALTEN = [
    ("Position", "position", 13),               # A
    ("Element", "ebkp_element", 9),             # B
    ("Element-Bezeichnung", "ebkp_bezeichnung", 22),  # C
    ("IFC-Klasse", "ifc_klasse", 22),           # D
    ("Typ-Merkmal", "typ_merkmal", 30),         # E
    ("Bezeichnung", "bezeichnung", 30),         # F  gelb
    ("Bauteile", "bauteile", 9),                # G
    ("Fachmodelle", "fachmodelle", 14),         # H
    ("Stück", "anzahl", 8),                     # I
    ("Länge (m)", "laenge", 10),                # J
    ("Fläche (m²)", "flaeche", 10),             # K
    ("Volumen (m³)", "volumen", 11),            # L
    ("Mengenart", "mengenart", 11),             # M  gelb, Auswahlliste
    ("Menge", None, 10),                        # N  Formel
    ("Einheit", None, 7),                       # O  Formel
    ("Einheitspreis (CHF)", None, 12),          # P  gelb, leer
    ("Kosten (CHF)", None, 13),                 # Q  Formel
    ("Hinweis", "hinweis", 30),                 # R
]
SPALTEN_OHNE_ELEMENT = [("GUID", "guid"), ("Fachmodell", "fachmodell"), ("Klasse", "klasse"),
                        ("Name", "name"), ("typ_schicht", "typ_schicht"), ("element", "element")]

KOPFZEILE = 4
ERSTE_DATENZEILE = 5
MENGENARTEN_TEXT = '"Stück","Länge","Fläche","Volumen"'   # Reihenfolge = Spalten I bis L
EINHEITEN_TEXT = '"Stk","m","m²","m³"'

FARBE_DUNKEL = "0F5257"
GELB = PatternFill("solid", fgColor="FFF2CC")
ORANGE = PatternFill("solid", fgColor="F8CBAD")     # Preis fehlt nach der Uebernahme aus einer frueheren Vorlage


def _formeln(zeile):
    """Excel-Formeln fuer Menge (N), Einheit (O) und Kosten (Q) einer Datenzeile.

    Menge: aus den Spalten I-L diejenige, die zur Mengenart in M passt (INDEX + MATCH).
    """
    passende_spalte = f"MATCH(M{zeile},{{{MENGENARTEN_TEXT}}},0)"
    return {
        "N": f"=INDEX(I{zeile}:L{zeile},{passende_spalte})",
        "O": f"=INDEX({{{EINHEITEN_TEXT}}},{passende_spalte})",
        "Q": f'=IF(P{zeile}="","",N{zeile}*P{zeile})',
    }


def _blatt_positionen(blatt, positionen, projekt):
    """Fuellt das Blatt «Positionen»: Titel, Spaltenkoepfe in Zeile 4, Daten ab Zeile 5, Total."""
    blatt.append([ohne_steuerzeichen(f"Preisvorlage {projekt}".strip())])
    blatt.append(["Gelbe Felder ausfüllen: Einheitspreis, bei Bedarf Mengenart und Bezeichnung. "
                  "Element, IFC-Klasse und Typ-Merkmal nicht ändern, sie verbinden die Zeile mit den Bauteilen."])
    blatt.append([])
    if "uebernahme" in positionen.columns:
        blatt["A3"] = "Orange: kein Preis aus der früheren Vorlage, bitte ergänzen (Grund in Spalte Hinweis)."
        blatt["A3"].fill = ORANGE
    blatt.append([kopf for kopf, _, _ in SPALTEN])
    blatt["A1"].font = Font(bold=True, size=14, color=FARBE_DUNKEL)
    for zelle in blatt[KOPFZEILE]:
        zelle.font = Font(bold=True, color="FFFFFF")
        zelle.fill = PatternFill("solid", fgColor=FARBE_DUNKEL)
        zelle.alignment = Alignment(wrap_text=True, vertical="top")

    for nummer, (_, position) in enumerate(positionen.iterrows()):
        zeile = ERSTE_DATENZEILE + nummer
        formeln = _formeln(zeile)
        werte = []
        for (_, spalte, _), buchstabe in zip(SPALTEN, "ABCDEFGHIJKLMNOPQR"):
            if spalte is not None:
                wert = position[spalte]
                werte.append(None if wert == "" else wert)
            else:
                werte.append(formeln.get(buchstabe))     # P (Einheitspreis) bleibt leer
        blatt.append([ohne_steuerzeichen(wert) for wert in werte])
        for (_, spalte, _), zelle in zip(SPALTEN, blatt[zeile]):
            if spalte is not None:           # nur unsere eigenen Formeln (N, O, Q) bleiben Formeln
                als_text(zelle)
        for buchstabe in "FMP":
            blatt[f"{buchstabe}{zeile}"].fill = GELB
        if "uebernahme" in positionen.columns:       # Preise aus einer frueheren Vorlage (mapping/preisuebernahme.py)
            blatt[f"P{zeile}"].value = position["einheitspreis"]
            if position["einheitspreis"] is None:
                blatt[f"P{zeile}"].fill = ORANGE

    letzte = ERSTE_DATENZEILE + len(positionen) - 1
    total_zeile = letzte + 2
    blatt.cell(total_zeile, 1, "Total (exkl. MwSt.)").font = Font(bold=True)
    blatt.cell(total_zeile, 17, f"=SUM(Q{ERSTE_DATENZEILE}:Q{letzte})").font = Font(bold=True)

    # Mengenart nur aus der Auswahlliste
    auswahl = DataValidation(type="list", formula1='"Stück,Länge,Fläche,Volumen"', allow_blank=False,
                             showErrorMessage=True, error="Bitte Stück, Länge, Fläche oder Volumen wählen.")
    blatt.add_data_validation(auswahl)
    auswahl.add(f"M{ERSTE_DATENZEILE}:M{letzte}")

    # Darstellung: Breiten, Zahlenformate, Kopf fixieren, Filter
    for (_, _, breite), buchstabe in zip(SPALTEN, "ABCDEFGHIJKLMNOPQR"):
        blatt.column_dimensions[buchstabe].width = breite
    for zeile in range(ERSTE_DATENZEILE, letzte + 1):
        blatt[f"I{zeile}"].number_format = "#,##0"
        for buchstabe in "JKLN":
            blatt[f"{buchstabe}{zeile}"].number_format = "#,##0.00"
    for zeile in range(ERSTE_DATENZEILE, total_zeile + 1):
        for buchstabe in "PQ":
            blatt[f"{buchstabe}{zeile}"].number_format = "#,##0.00"
    blatt.freeze_panes = f"C{ERSTE_DATENZEILE}"
    blatt.auto_filter.ref = f"A{KOPFZEILE}:R{letzte}"


def _blatt_ohne_element(blatt, bauteile):
    """Blatt «Ohne Element»: Bauteile, die in Stufe 1 kein Element bekommen haben."""
    blatt.append(["Bauteile ohne eBKP-T-Element (nicht in der Vorlage). Zuordnung ergänzen."])
    blatt.append([])
    blatt.append([])
    blatt.append([kopf for kopf, _ in SPALTEN_OHNE_ELEMENT])
    for zelle in blatt[KOPFZEILE]:
        zelle.font = Font(bold=True)
    ohne = bauteile[bauteile["ebkp_element"].isna()]
    for _, bauteil in ohne.iterrows():
        blatt.append([ohne_steuerzeichen(bauteil.get(spalte)) for _, spalte in SPALTEN_OHNE_ELEMENT])
        for zelle in blatt[blatt.max_row]:
            als_text(zelle)
    for buchstabe, breite in zip("ABCDEF", [24, 12, 30, 40, 40, 40]):
        blatt.column_dimensions[buchstabe].width = breite


def schreibe_preisvorlage(positionen, bauteile, projekt="", ziel=None):
    """Erzeugt die Preisvorlage und gibt sie als Bytes zurueck (fuer st.download_button).

    positionen: Tabelle aus mapping/position.py positionen_vorschlagen,
                optional mit Preisen aus mapping/preisuebernahme.py uebernehme_preise
    bauteile:   Bauteiltabelle nach Stufe 1 (fuer das Blatt «Ohne Element»)
    ziel:       optionaler Dateipfad; dann wird die Vorlage zusaetzlich dort gespeichert.
    """
    mappe = Workbook()
    blatt = mappe.active
    blatt.title = "Positionen"
    _blatt_positionen(blatt, positionen, projekt)
    _blatt_ohne_element(mappe.create_sheet("Ohne Element"), bauteile)

    puffer = io.BytesIO()
    mappe.save(puffer)
    daten = puffer.getvalue()
    if ziel is not None:
        Path(ziel).parent.mkdir(parents=True, exist_ok=True)
        Path(ziel).write_bytes(daten)
    return daten


# Beim Einlesen: Excel-Spaltenkopf -> Spalte (alle mit Daten, dazu der Einheitspreis)
SPALTEN_EINLESEN = {kopf: spalte for kopf, spalte, _ in SPALTEN if spalte is not None}
SPALTEN_EINLESEN["Einheitspreis (CHF)"] = "einheitspreis"
TEXTSPALTEN = ["position", "ebkp_element", "ebkp_bezeichnung", "ifc_klasse", "typ_merkmal", "bezeichnung", "mengenart"]
MENGENARTEN = ["Stück", "Länge", "Fläche", "Volumen"]


def _zelltext(wert):
    """Zellinhalt als bereinigter Text; leer/NaN -> ""."""
    if wert is None or (isinstance(wert, float) and pd.isna(wert)):
        return ""
    return " ".join(str(wert).split())


def _mengenart(text):
    """Schreibweise vereinheitlichen («stück» -> «Stück»); Unbekanntes bleibt, wie es ist (meldet vorlage_checks)."""
    for art in MENGENARTEN:
        if text.lower() == art.lower():
            return art
    return text


def _preis(wert):
    """Einheitspreis als Zahl. Auch Text mit Tausender-Apostroph («65'000») gilt; alles Unklare -> NaN.

    Kommas bleiben unklar: «1,500» koennte 1.5 oder 1500 heissen. Wahr/Falsch waere fuer Python 1/0.
    """
    if isinstance(wert, bool):
        return float("nan")
    if isinstance(wert, str):
        wert = wert.strip().replace("'", "").replace("’", "")
    zahl = pd.to_numeric(wert, errors="coerce") if isinstance(wert, (str, int, float)) else float("nan")
    return float(zahl) if math.isfinite(zahl) else float("nan")


def lese_preisvorlage(quelle):
    """Liest die ausgefuellte Preisvorlage (Pfad oder hochgeladene Datei) als Tabelle, eine Zeile je Position.

    Spalten wie bei positionen_vorschlagen, dazu einheitspreis (Zahl oder NaN),
    einheitspreis_text (Originaleintrag, fuer Meldungen) und excel_zeile.
    Zeilen ohne Element (Leerzeile, Total) werden weggelassen.
    Fehlende Spalten meldet validation/vorlage_checks.py; nur wenn die Datei gar nicht lesbar ist
    oder das Blatt «Positionen» fehlt, gibt es einen ValueError.
    """
    try:
        excel = pd.ExcelFile(quelle)
    except Exception as fehler:      # z.B. falsche Datei hochgeladen
        raise ValueError("Die Preisvorlage ist keine lesbare Excel-Datei (.xlsx).") from fehler
    if "Positionen" not in excel.sheet_names:
        raise ValueError("In der Preisvorlage fehlt das Blatt «Positionen». "
                         "Bitte die vom Programm erzeugte Vorlage verwenden.")

    # header: pandas zaehlt ab 0, Excel-Zeile 4 = 3. Preise unveraendert lesen, sonst wuerde WAHR zu 1
    vorlage = excel.parse("Positionen", header=KOPFZEILE - 1, dtype={"Einheitspreis (CHF)": object})
    vorlage.columns = [_zelltext(spalte) for spalte in vorlage.columns]
    vorlage = vorlage.rename(columns=SPALTEN_EINLESEN)
    vorlage["excel_zeile"] = vorlage.index + ERSTE_DATENZEILE

    if "ebkp_element" in vorlage.columns:
        vorlage = vorlage[vorlage["ebkp_element"].notna()]
    for spalte in TEXTSPALTEN:
        if spalte in vorlage.columns:
            vorlage[spalte] = vorlage[spalte].map(_zelltext)
    if "mengenart" in vorlage.columns:
        vorlage["mengenart"] = vorlage["mengenart"].map(_mengenart)
    if "einheitspreis" in vorlage.columns:
        vorlage["einheitspreis_text"] = vorlage["einheitspreis"].map(_zelltext)
        vorlage["einheitspreis"] = vorlage["einheitspreis"].map(_preis).astype(float)
    return vorlage.reset_index(drop=True)


if __name__ == "__main__":
    # Test im Terminal: python -m export.preisvorlage
    from importers.ifc_reader import lese_alle_ifc
    from importers.zuordnung_reader import lese_zuordnung
    from mapping.element import ordne_elemente
    from mapping.position import bestimme_typ_merkmal, positionen_vorschlagen

    pd.set_option("display.width", 200)
    zuordnung = lese_zuordnung()
    bauteile = lese_alle_ifc("daten", zuordnung["einstellungen"])
    bauteile, _ = ordne_elemente(bauteile, zuordnung["elemente"])
    bauteile = bestimme_typ_merkmal(bauteile, zuordnung["typ_schluessel"])
    positionen = positionen_vorschlagen(bauteile, zuordnung["mengenart"])

    ziel = "daten/ausgabe/Selbsttest_Preisvorlage.xlsx"
    daten = schreibe_preisvorlage(positionen, bauteile, "25.011 Sanierung Gimenenstrasse", ziel=ziel)
    print(f"Geschrieben: {ziel} ({len(daten) // 1024} KB)")
    print("Positionen:", len(positionen), "(Soll: 146)")

    # Vergleich mit der Testdatei, immer ueber die Kombination (nicht die Positionsnummer)
    def schluessel(tabelle, element, klasse, merkmal):
        merkmal_klein = tabelle[merkmal].fillna("").map(lambda t: " ".join(str(t).split()).lower())
        return list(zip(tabelle[element], tabelle[klasse].fillna(""), merkmal_klein))

    test = pd.read_excel("daten/test/Preisvorlage_25.011_Test.xlsx", sheet_name="Positionen", header=3)
    test = test.dropna(subset=["Element"])
    test.index = schluessel(test, "Element", "IFC-Klasse", "Typ-Merkmal")
    ist = positionen.copy()
    ist.index = schluessel(ist, "ebkp_element", "ifc_klasse", "typ_merkmal")

    vergleich = {"Bauteile": "bauteile", "Stück": "anzahl", "Länge (m)": "laenge",
                 "Fläche (m²)": "flaeche", "Volumen (m³)": "volumen"}
    nur_test = set(test.index) - set(ist.index)
    nur_ist = set(ist.index) - set(test.index)
    print("Nur in der Testdatei:", nur_test or "keine")
    print("Nur im Programm:     ", nur_ist or "keine")
    abweichungen = []
    for kombi in test.index.intersection(ist.index):
        for test_spalte, ist_spalte in vergleich.items():
            if abs(test.at[kombi, test_spalte] - ist.at[kombi, ist_spalte]) > 0.01:
                abweichungen.append((kombi, test_spalte, test.at[kombi, test_spalte], round(ist.at[kombi, ist_spalte], 3)))
    print("Mengen-Abweichungen > 0.01:", len(abweichungen))
    for eintrag in abweichungen:
        print("  ", eintrag)
    gleiche_art = sum(test.at[k, "Mengenart"] == ist.at[k, "mengenart"] for k in test.index.intersection(ist.index))
    print("Mengenart wie Testdatei:", gleiche_art, "von", len(ist), "(Soll: 130 von 146)")

    rand = zuordnung["typ_schluessel"].iloc[0]["ebkp_element"]     # Element der Randstein-Regel
    beispiele = [(rand, "IfcKerb", "4.21"), (rand, "IfcBuiltElement", "randsteinbeton"),
                 (rand, "IfcKerb", "4.84 übergang")]
    for kombi in beispiele:
        p = ist.loc[[kombi]].iloc[0]
        print(f"  {p['position']:10} {kombi[2]:15} {p['bauteile']:3} Bauteile  Stk {p['anzahl']:.0f}  "
              f"Länge {p['laenge']:.2f}  Volumen {p['volumen']:.3f}  Mengenart {p['mengenart']}")
    print("Positionen mit Hinweis:")
    print(ist[ist["hinweis"] != ""][["position", "typ_merkmal", "mengenart", "hinweis"]].to_string(index=False))
