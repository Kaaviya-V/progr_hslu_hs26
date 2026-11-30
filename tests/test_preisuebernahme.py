"""Preise aus einer frueheren Vorlage uebernehmen. Erfundene Daten, laeuft ohne IFC und Zuordnung."""

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from export.preisvorlage import lese_preisvorlage, schreibe_preisvorlage
from mapping.preisuebernahme import NEU, NICHT_UEBERNOMMEN, OHNE_PREIS, UEBERNOMMEN, uebernehme_preise


def position(merkmal="Typ A", klasse="IfcKerb", mengenart="Länge", element="X 1.1", **werte):
    return {"position": f"{element}.101", "ebkp_element": element, "ebkp_bezeichnung": "Platzhalter",
            "ifc_klasse": klasse, "typ_merkmal": merkmal, "bezeichnung": merkmal, "bauteile": 1,
            "fachmodelle": "T", "anzahl": 1, "laenge": 10.0, "flaeche": 0.0, "volumen": 2.0,
            "mengenart": mengenart, "hinweis": "", **werte}


def frueher(preis=50.0, zeile=5, **werte):
    return {**position(**werte), "einheitspreis": preis, "einheitspreis_text": str(preis), "excel_zeile": zeile}


def uebernimm(neue, alte):
    return uebernehme_preise(pd.DataFrame(neue), pd.DataFrame(alte))


@pytest.mark.parametrize("alte, art, preis, mengenart", [
    ([frueher()], UEBERNOMMEN, 50.0, "Länge"),
    ([frueher(mengenart="Volumen")], UEBERNOMMEN, 50.0, "Volumen"),
    ([frueher(position="X 1.1.999")], UEBERNOMMEN, 50.0, "Länge"),       # Nummer ist egal
    ([frueher(merkmal=" TYP  a ")], UEBERNOMMEN, 50.0, "Länge"),         # Schreibweise ist egal
    ([frueher(klasse="")], UEBERNOMMEN, 50.0, "Länge"),                  # leere Klasse = egal
    ([frueher(), frueher(zeile=6)], UEBERNOMMEN, 50.0, "Länge"),         # doppelt, aber gleich
    ([frueher(klasse="", preis=1.0), frueher()], UEBERNOMMEN, 50.0, "Länge"),  # genaue Klasse gewinnt
    ([frueher(merkmal="Typ B")], NEU, None, "Länge"),
    ([frueher(element="X 1.2")], NEU, None, "Länge"),
    ([frueher(klasse="IfcCourse")], NEU, None, "Länge"),
    ([frueher(merkmal="")], NEU, None, "Länge"),                         # Rueckfallpreis nicht kopieren
    ([frueher(preis=float("nan"), mengenart="Volumen")], OHNE_PREIS, None, "Volumen"),
    ([frueher(preis=0.0)], OHNE_PREIS, None, "Länge"),
    ([frueher(preis=-5.0)], OHNE_PREIS, None, "Länge"),
    ([frueher(mengenart="Meter")], NICHT_UEBERNOMMEN, None, "Länge"),    # Preis gehoert zur Mengenart
    ([frueher(), frueher(preis=60.0)], NICHT_UEBERNOMMEN, None, "Länge"),
    ([frueher(), frueher(mengenart="Volumen")], NICHT_UEBERNOMMEN, None, "Länge"),
])
def test_regeln(alte, art, preis, mengenart):
    ergebnis, _ = uebernimm([position()], alte)
    zeile = ergebnis.iloc[0]
    assert (zeile["uebernahme"], zeile["einheitspreis"], zeile["mengenart"]) == (art, preis, mengenart)
    assert (zeile["hinweis"] == "") == (art == UEBERNOMMEN)


def test_menge_0_wird_gemeldet():
    ergebnis, meldungen = uebernimm([position()], [frueher(mengenart="Fläche")])
    assert "Menge in Fläche ist 0" in ergebnis.iloc[0]["hinweis"]
    assert len(meldungen) == 1


def test_weggefallene_position_wird_gemeldet():
    _, meldungen = uebernimm([position()], [frueher(), frueher(merkmal="Weg", zeile=9)])
    assert len(meldungen) == 1
    assert "Weg" in meldungen.iloc[0]["meldung"] and meldungen.iloc[0]["excel_zeile"] == 9


def test_original_bleibt_unveraendert():
    neue = pd.DataFrame([position()])
    kopie = neue.copy()
    uebernehme_preise(neue, pd.DataFrame([frueher(mengenart="Volumen")]))
    pd.testing.assert_frame_equal(neue, kopie)


def test_excel_hin_und_zurueck():
    """Uebernommener Preis steht im Excel, neue Zeile ist leer und anders gefaerbt als Eingabefelder."""
    ergebnis, _ = uebernimm([position(), position(merkmal="Neu")], [frueher(preis=12.5)])
    daten = schreibe_preisvorlage(ergebnis, pd.DataFrame({"ebkp_element": ["X 1.1"]}))
    blatt = load_workbook(io.BytesIO(daten))["Positionen"]
    assert blatt["P5"].value == 12.5 and blatt["P6"].value is None
    assert blatt["P5"].fill.fgColor.rgb != blatt["P6"].fill.fgColor.rgb
    gelesen = lese_preisvorlage(io.BytesIO(daten))
    assert gelesen["einheitspreis"].iloc[0] == 12.5 and pd.isna(gelesen["einheitspreis"].iloc[1])
