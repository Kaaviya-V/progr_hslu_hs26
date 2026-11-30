"""Ablauf teil_1 / teil_2 und merkwuerdige Dateien. Erfundene Daten, laeuft ohne IFC und echte Zuordnung.

Die IFC werden nicht gelesen: Die Bauteiltabelle wird dem Ablauf direkt untergeschoben (monkeypatch).
"""

import io

import pandas as pd
import pytest
from openpyxl import Workbook, load_workbook

import pipeline
from importers.zuordnung_reader import lese_zuordnung

ZUORDNUNG = {
    "Elemente": [["Stichwort 1", "Stichwort 2 (optional)", "IFC-Klasse (optional)", "Element", "Bezeichnung", "Hinweis"],
                 ["Randstein", None, None, "X 1.1", "Platzhalter 1", None],
                 ["Belag", None, None, "X 1.2", "Platzhalter 2", None],
                 [None, None, "IfcWall", "X 1.3", "Platzhalter 3", None]],
    "Typ-Schlüssel": [["Element", "IFC-Klasse", "Felder", "Modus", "Suchmuster (Regex)", "Beispiel"],
                      ["X 1.1", "IfcKerb", "typ_schicht", "Muster", r"Typ (\d)", None],
                      ["*", "*", "element, name", "enthält", None, None]],
    "Mengenart": [["Element", "IFC-Klasse", "Mengenart", "Bemerkung"],
                  ["X 1.1", "*", "Länge", None], ["*", "IfcCourse", "Fläche", None]],
    "Einstellungen": [["Feld", "Property-Set", "Property-Name", "Einheit"]]
    + [[feld, "P", feld, None] for feld in ["bereich", "bauteilgruppe", "typ_schicht", "element",
                                            "stueck", "laenge", "flaeche", "volumen"]],
}


def zuordnung(aendere=None):
    """Zuordnung als Excel im Speicher; aendere(mappe) kann sie vorher verfaelschen."""
    mappe = Workbook()
    mappe.remove(mappe.active)
    for name, zeilen in ZUORDNUNG.items():
        blatt = mappe.create_sheet(name)
        for nummer, zeile in enumerate(zeilen, start=4):
            for spalte, wert in enumerate(zeile, start=1):
                blatt.cell(nummer, spalte).value = wert
    if aendere:
        aendere(mappe)
    puffer = io.BytesIO()
    mappe.save(puffer)
    return io.BytesIO(puffer.getvalue())


def bauteil(guid, klasse="IfcKerb", name="Randstein", typ="Typ 1", **werte):
    return {"datei": "a_T.ifc", "fachmodell": "T", "guid": guid, "klasse": klasse, "name": name, "bereich": "B",
            "bauteilgruppe": "G", "typ_schicht": typ, "element": name, "anzahl": 1, "laenge": 10.0, "flaeche": 4.0,
            "volumen": 2.0, "mengenquelle": "P", "ersatzfelder": None, **werte}


BAUTEILE = [bauteil("A"), bauteil("B"), bauteil("C", typ="Typ 2"), bauteil("D", "IfcCourse", "Belag rot", "Belag rot")]


@pytest.fixture
def starte(monkeypatch):
    """Funktion, die teil_1 mit einer erfundenen Bauteiltabelle ausfuehrt."""
    def _starte(teile=BAUTEILE, zuordnung_datei=None):
        monkeypatch.setattr(pipeline, "_lese_ifc", lambda dateien, einstellungen: pd.DataFrame(teile))
        return pipeline.teil_1(["a_T.ifc"], zuordnung_datei=zuordnung_datei or zuordnung())
    return _starte


def ausgefuellt(ergebnis, aendere=None, preis=10):
    """Vorlage aus teil_1 mit Preisen; aendere(blatt) kann sie vorher verfaelschen."""
    mappe = load_workbook(io.BytesIO(ergebnis["vorlage_excel"]))
    blatt = mappe["Positionen"]
    for zeile in range(5, 5 + len(ergebnis["positionen"])):
        blatt.cell(zeile, 16).value = preis
    if aendere:
        aendere(blatt)
    puffer = io.BytesIO()
    mappe.save(puffer)
    return io.BytesIO(puffer.getvalue())


def setze(zeile, spalte, wert):
    def _setze(blatt):
        blatt.cell(zeile, spalte).value = wert
    return _setze


def texte(ergebnis):
    return " ".join(text for tabelle in ergebnis["meldungen"].values() for text in tabelle["meldung"])


# --- Normaler Ablauf --------------------------------------------------------------------

def test_ganzer_ablauf(starte):
    e1 = starte()
    assert e1["gestoppt_bei"] is None and len(e1["positionen"]) == 3
    e2 = pipeline.teil_2(e1, ausgefuellt(e1))
    # Randsteine 3 x 10 m, Belag 4 m², je CHF 10
    assert e2["gestoppt_bei"] is None and e2["total"] == pytest.approx(340)
    assert set(e2["bauteile"]["status"]) == {"Typ"}
    assert load_workbook(io.BytesIO(e2["excel"])).sheetnames[0] == "Zusammenfassung"


def test_teil_2_veraendert_teil_1_nicht(starte):
    e1 = starte()
    pipeline.teil_2(e1, ausgefuellt(e1))
    assert "kosten" not in e1 and "Vorlage prüfen" not in e1["meldungen"] and "status" not in e1["bauteile"]


def test_rueckfall_und_ohne_preis(starte):
    e1 = starte()

    def aendere(blatt):
        blatt.cell(5, 16).value = None      # Belag oder Typ 1 ohne Preis
        blatt.cell(6, 5).value = None       # wird zur Rueckfallposition
    e2 = pipeline.teil_2(e1, ausgefuellt(e1, aendere))
    assert set(e2["bauteile"]["status"]) == {"Typ", "geschätzt", "ohne Preis"}
    assert e2["bauteile"].loc[e2["bauteile"]["status"] == "ohne Preis", "kosten"].isna().all()


# --- Teil 1 haelt an --------------------------------------------------------------------

@pytest.mark.parametrize("teile, schritt", [
    (BAUTEILE + [bauteil("A")], "Modellprüfung"),                                   # GUID doppelt
    ([bauteil("A", "IfcProxy", "unbekannt")], "Elemente"),                          # kein Element
    ([], "IFC einlesen"),
])
def test_teil_1_haelt_an(starte, teile, schritt):
    e1 = starte(teile)
    assert e1["gestoppt_bei"] == schritt and "vorlage_excel" not in e1
    with pytest.raises(ValueError):
        pipeline.teil_2(e1, io.BytesIO())
    with pytest.raises(ValueError):
        pipeline.gesamtmodell(e1, [])


def test_konflikt_haelt_an(starte):
    e1 = starte(zuordnung_datei=zuordnung(lambda m: m["Elemente"].append(["Randstein", None, None, "X 1.9", "P9"])))
    assert e1["gestoppt_bei"] == "Elemente" and "Konflikt" in texte(e1)


# --- Falsche oder kaputte Vorlage -------------------------------------------------------

@pytest.mark.parametrize("spalte", [1, 2, 3, 4, 5, 6, 13, 16])
def test_fehlende_spalte_haelt_an(starte, spalte):
    e1 = starte()
    e2 = pipeline.teil_2(e1, ausgefuellt(e1, setze(4, spalte, "falsch")))
    assert e2["gestoppt_bei"] == "Vorlage prüfen" and "fehlt" in texte(e2) and "total" not in e2


def andere_codes(blatt):
    for zeile in range(5, 8):
        blatt.cell(zeile, 2).value = "Y 1.1"


@pytest.mark.parametrize("aendere, text", [
    (setze(5, 13, "Meter"), "Meter"),
    (andere_codes, "passt nicht zum Modell"),
    (lambda blatt: blatt.delete_rows(5, 50), "keine Positionen"),
    (lambda blatt: [setze(6, s, blatt.cell(5, s).value)(blatt) for s in range(1, 7)], "gleiche Kombination"),
])
def test_fehler_in_vorlage_haelt_an(starte, aendere, text):
    e1 = starte()
    e2 = pipeline.teil_2(e1, ausgefuellt(e1, aendere))
    assert e2["gestoppt_bei"] == "Vorlage prüfen" and text in texte(e2)
    assert "total" not in e2 and "excel" not in e2


@pytest.mark.parametrize("datei", [io.BytesIO(b"kein Excel"), "gibt_es_nicht.xlsx", zuordnung()])
def test_falsche_datei_als_vorlage(starte, datei):
    e2 = pipeline.teil_2(starte(), datei)
    assert e2["gestoppt_bei"] == "Vorlage prüfen" and "total" not in e2


def test_vorlage_passt_nur_teilweise(starte):
    e1 = starte()
    e2 = pipeline.teil_2(e1, ausgefuellt(e1, lambda blatt: [setze(z, 5, f"anderer Typ {z}")(blatt) for z in (5, 6)]))
    assert e2["gestoppt_bei"] is None and "Gehört sie zu diesem Modellstand?" in texte(e2)


@pytest.mark.parametrize("preis, erwartet", [
    (10, 10), (10.5, 10.5), ("65'000", 65000), ("65’000", 65000), (" 12 ", 12),
    ("inf", None), ("1e400", None), ("nan", None), (True, None), ("1,500", None), ("CHF 5", None), (None, None),
    (0, None), (-5, None),
])
def test_preise(starte, preis, erwartet):
    e1 = starte()
    e2 = pipeline.teil_2(e1, ausgefuellt(e1, preis=preis))
    assert e2["total"] == pytest.approx(34 * erwartet if erwartet else 0)
    assert ("ohne Preis" in set(e2["bauteile"]["status"])) == (erwartet is None)


# --- Falsche oder kaputte Zuordnung -----------------------------------------------------

def zelle(blatt, adresse, wert):
    return lambda mappe: setattr(mappe[blatt][adresse], "value", wert)


@pytest.mark.parametrize("aendere, text", [
    (zelle("Elemente", "E5", None), "Bezeichnung fehlt"),
    (zelle("Elemente", "A5", None), "weder Stichwort"),
    (lambda m: m["Elemente"].append(["Stein", None, None, "X 1.1", "andere"]), "andere Bezeichnung"),
    (lambda m: m["Elemente"].append([None, None, "IfcWall", "X 1.1", "Platzhalter 1"]), "anderen Element"),
    (zelle("Typ-Schlüssel", "C5", None), "Felder fehlen"),
    (zelle("Typ-Schlüssel", "C5", "gibtsnicht"), "unbekanntes Feld"),
    (zelle("Typ-Schlüssel", "D5", "xx"), "Modus"),
    (zelle("Typ-Schlüssel", "E5", "Typ ("), "Suchmuster"),
    (zelle("Typ-Schlüssel", "E5", "Typ"), "Suchmuster"),
    (zelle("Typ-Schlüssel", "E5", 4), "Suchmuster"),
    (zelle("Typ-Schlüssel", "E5", None), "Suchmuster"),
    (zelle("Mengenart", "C5", "Meter"), "Mengenart muss"),
    (zelle("Einstellungen", "A8", "xx"), "«element»"),
    (zelle("Einstellungen", "B9", None), "«anzahl»"),
    (lambda m: m.remove(m["Mengenart"]), "fehlen die Blätter"),
    (zelle("Elemente", "D4", "xx"), "fehlen die Spalten"),
])
def test_ungueltige_zuordnung(starte, aendere, text):
    e1 = starte(zuordnung_datei=zuordnung(aendere))
    assert e1["gestoppt_bei"] == "Zuordnung lesen" and text in texte(e1)


def test_zahl_als_stichwort():
    assert lese_zuordnung(zuordnung(zelle("Elemente", "A5", 422)))["elemente"]["stichwort_1"].iloc[0] == "422"


# --- Fremde Texte im Excel --------------------------------------------------------------

@pytest.mark.parametrize("name", ["Randstein =1+1", "=HYPERLINK(1) Randstein", "Rand\x01stein Randstein"])
def test_texte_aus_dem_ifc_sind_ungefaehrlich(starte, name):
    e1 = starte([bauteil("A", "IfcBuiltElement", name), bauteil("B", "IfcProxy", "=" + name.replace("Randstein", ""))])
    e2 = pipeline.teil_2(e1, ausgefuellt(e1))
    for daten, erlaubt in [(e1["vorlage_excel"], "NOQ"), (e2["excel"], "")]:
        for blatt in load_workbook(io.BytesIO(daten)):
            formeln = [z.coordinate for zeile in blatt.iter_rows() for z in zeile
                       if z.data_type == "f" and z.column_letter not in erlaubt]
            assert formeln == []
    assert "Typ" in set(e2["bauteile"]["status"])
