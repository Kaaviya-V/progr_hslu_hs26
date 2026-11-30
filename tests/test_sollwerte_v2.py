"""Version 2: Vergleich mit den Sollwerten (CLAUDE.md «Testfall – Version 2»).

Ausfuehren im Terminal: python -m pytest tests -v
IFC-Dateien, config/zuordnung.xlsx und die Testdatei liegen nur lokal; fehlen sie, werden die Tests uebersprungen.

Vergleich immer ueber die Kombination (Element, IFC-Klasse, Typ-Merkmal), nie ueber die Positionsnummer.

Toleranz Total: Die Testdatei enthaelt gerundete Mengen (Laenge/Flaeche 2 Stellen, Volumen 3 Stellen).
Mit diesen Mengen ergibt sich CHF 918'679.20, mit den exakten IFC-Mengen CHF 918'682.41.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from calculation.costs import berechne_kosten_v2
from export.preisvorlage import lese_preisvorlage
from importers.ifc_reader import lese_alle_ifc
from importers.zuordnung_reader import ZUORDNUNG_DATEI, lese_zuordnung
from mapping.element import ordne_elemente
from mapping.position import (MENGENSPALTEN, STATUS_TYP, bestimme_typ_merkmal, positionen_vorschlagen,
                              setze_status, vergleichstext)
from validation.model_checks import FEHLER
from validation.vorlage_checks import pruefe_vorlage

DATEN = Path(__file__).parent.parent / "daten"
TESTDATEI = DATEN / "test" / "Preisvorlage_25.011_Test.xlsx"
SOLLWERTE_DATEI = DATEN / "test" / "sollwerte_v2.json"

TOLERANZ_MENGE = 0.01
TOLERANZ_CHF = 1.0
SOLL_TOTAL_DATEI = 918_679.20     # mit den gerundeten Mengen der Testdatei
SOLL_TOTAL_EXAKT = 918_682.41     # mit den exakten IFC-Mengen
# Bekannte Abweichung (in sollwerte_v2.json, Ursache ungeklaert): Die Testdatei hat 423.18 m², das Modell ergibt 423.20 m².
# Nicht massgebend, die Position wird nach Volumen abgerechnet (76.567 m³ stimmt).

if not (TESTDATEI.exists() and ZUORDNUNG_DATEI.exists() and SOLLWERTE_DATEI.exists() and list(DATEN.glob("*.ifc"))):
    pytest.skip("IFC-Dateien, config/zuordnung.xlsx, Testdatei oder sollwerte_v2.json fehlen", allow_module_level=True)

# Sollwerte mit echten eBKP-T-Codes liegen nur lokal (Lizenz CRB)
SOLLWERTE = json.loads(SOLLWERTE_DATEI.read_text(encoding="utf-8"))
SOLL_ANZAHL_JE_ELEMENT = SOLLWERTE["anzahl_je_element"]
BEKANNTE_ABWEICHUNGEN = {(tuple(kombi), spalte) for kombi, spalte in SOLLWERTE["bekannte_abweichungen"]}


def _kombination(element, klasse, merkmal):
    return (element, klasse or "", vergleichstext(merkmal))


@pytest.fixture(scope="module")
def ergebnis():
    """Ganzer Ablauf V2 einmal fuer alle Tests."""
    zuordnung = lese_zuordnung()
    bauteile = lese_alle_ifc(DATEN, zuordnung["einstellungen"])
    bauteile, element_meldungen = ordne_elemente(bauteile, zuordnung["elemente"])
    bauteile = bestimme_typ_merkmal(bauteile, zuordnung["typ_schluessel"])
    positionen = positionen_vorschlagen(bauteile, zuordnung["mengenart"])

    vorlage = lese_preisvorlage(TESTDATEI)
    vorlage_meldungen = pruefe_vorlage(vorlage, bauteile)
    mit_status = setze_status(bauteile, vorlage)
    kosten = berechne_kosten_v2(mit_status, vorlage)
    return {"bauteile": mit_status, "element_meldungen": element_meldungen, "positionen": positionen,
            "vorlage": vorlage, "vorlage_meldungen": vorlage_meldungen, "kosten": kosten}


# --- Stufe 1: Elemente ---------------------------------------------------------------

def test_852_bauteile_alle_mit_element(ergebnis):
    bauteile = ergebnis["bauteile"]
    assert len(bauteile) == 852
    assert bauteile["ebkp_element"].notna().all()


def test_keine_konflikte(ergebnis):
    assert (ergebnis["element_meldungen"]["schwere"] == FEHLER).sum() == 0


def test_anzahl_je_element(ergebnis):
    anzahl = ergebnis["bauteile"]["ebkp_element"].value_counts()
    assert len(anzahl) == 32
    for element, soll in SOLL_ANZAHL_JE_ELEMENT.items():
        assert anzahl.get(element, 0) == soll, element


# --- Stufe 2: Vorlage erzeugen ---------------------------------------------------------

def test_146_positionen_gleiche_kombinationen(ergebnis):
    positionen, vorlage = ergebnis["positionen"], ergebnis["vorlage"]
    assert len(positionen) == 146
    ist = {_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal) for p in positionen.itertuples()}
    soll = {_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal) for p in vorlage.itertuples()}
    assert ist == soll


def test_mengen_je_kombination(ergebnis):
    """Anzahl Bauteile und Mengen (Spalten I–L) je Kombination wie in der Testdatei (±0.01)."""
    vorlage = ergebnis["vorlage"].copy()
    vorlage.index = [_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal) for p in vorlage.itertuples()]
    abweichungen = []
    for position in ergebnis["positionen"].itertuples():
        kombi = _kombination(position.ebkp_element, position.ifc_klasse, position.typ_merkmal)
        for spalte in ["bauteile", "anzahl", "laenge", "flaeche", "volumen"]:
            differenz = abs(getattr(position, spalte) - vorlage.at[kombi, spalte])
            if differenz > TOLERANZ_MENGE and (kombi, spalte) not in BEKANNTE_ABWEICHUNGEN:
                abweichungen.append((kombi, spalte, differenz))
    assert abweichungen == []


@pytest.mark.parametrize("kombi, spalte, soll", [(tuple(k), s, w) for k, s, w in SOLLWERTE["beispiele"]])
def test_beispiele(ergebnis, kombi, spalte, soll):
    positionen = ergebnis["positionen"]
    treffer = positionen[[_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal) == kombi
                          for p in positionen.itertuples()]]
    assert len(treffer) == 1
    assert treffer.iloc[0][spalte] == pytest.approx(soll, abs=TOLERANZ_MENGE)


def test_mengenart_vorschlag_130_von_146(ergebnis):
    vorlage = ergebnis["vorlage"]
    soll = {_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal): p.mengenart for p in vorlage.itertuples()}
    gleich = sum(soll[_kombination(p.ebkp_element, p.ifc_klasse, p.typ_merkmal)] == p.mengenart
                 for p in ergebnis["positionen"].itertuples())
    assert gleich == 130


# --- Vorlage einlesen, pruefen, rechnen ------------------------------------------------

def test_vorlage_ohne_fehler_und_ohne_preis(ergebnis):
    meldungen = ergebnis["vorlage_meldungen"]
    assert (meldungen["schwere"] == FEHLER).sum() == 0
    assert (meldungen["pruefung"] == "ohne Preis").sum() == 0


def test_nagelwand_menge_0_als_hinweis(ergebnis):
    meldungen = ergebnis["vorlage_meldungen"]
    nagelwand = meldungen[(meldungen["pruefung"] == "Menge 0") & meldungen["meldung"].str.contains("Nagelwand")]
    assert len(nagelwand) == 1


def test_status_alle_typ(ergebnis):
    assert (ergebnis["bauteile"]["status"] == STATUS_TYP).all()


def test_total_mit_mengen_der_testdatei(ergebnis):
    """Gleiche Preise und Mengenarten wie die Testdatei, aber mit deren gerundeten Mengen -> Sollwert."""
    positionen, vorlage = ergebnis["kosten"]["positionen"], ergebnis["vorlage"]
    menge_datei = [vorlage.at[zeile, MENGENSPALTEN[art]] for zeile, art in zip(positionen.index, positionen["mengenart"])]
    total = (pd.Series(menge_datei, index=positionen.index) * positionen["einheitspreis"]).sum()
    assert total == pytest.approx(SOLL_TOTAL_DATEI, abs=TOLERANZ_CHF)


def test_total_exakt(ergebnis):
    assert ergebnis["kosten"]["total"] == pytest.approx(SOLL_TOTAL_EXAKT, abs=TOLERANZ_CHF)


def test_summen_passen_zusammen(ergebnis):
    """Total = Summe der Positionen = Summe der Elemente = Summe der Hauptgruppen = Summe der Bauteile."""
    kosten = ergebnis["kosten"]
    total = kosten["total"]
    assert kosten["positionen"]["kosten"].sum() == pytest.approx(total)
    assert kosten["elemente"]["kosten"].sum() == pytest.approx(total)
    assert kosten["hauptgruppen"]["kosten"].sum() == pytest.approx(total)
    assert kosten["bauteile"]["kosten"].sum() == pytest.approx(total)
