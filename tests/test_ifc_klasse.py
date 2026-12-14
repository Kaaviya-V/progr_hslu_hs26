"""Stufe 1: Die IFC-Klasse wird bei der Zuordnung beruecksichtigt (erfundene Regeln und Bauteile)."""

import pandas as pd

from mapping.element import ordne_elemente


def regel(element, stichwort=None, klasse=None, zeile=5):
    return {"stichwort_1": stichwort, "stichwort_2": None, "ifc_klasse": klasse, "ebkp_element": element,
            "ebkp_bezeichnung": f"Bezeichnung {element}", "hinweis": None, "excel_zeile": zeile}


def ordne(klasse, name, *regeln):
    """Ordnet ein einzelnes Bauteil zu und gibt (Element, Element ueber, Anzahl Meldungen) zurueck."""
    bauteil = {"guid": "G1", "fachmodell": "TEST", "klasse": klasse, "name": name, "element": None,
               "typ_schicht": None, "bauteilgruppe": None, "datei": "test.ifc"}
    bauteile, meldungen = ordne_elemente(pd.DataFrame([bauteil]), pd.DataFrame(regeln).astype(object))
    zeile = bauteile.iloc[0]
    return zeile["ebkp_element"], zeile["element_ueber"], len(meldungen)


def test_stichwort_gilt_nur_bei_passender_klasse():
    regeln = [regel("X 1", "Stein", "IfcKerb")]
    assert ordne("IfcKerb", "Stein 12", *regeln)[0] == "X 1"
    assert ordne("IfcCourse", "Stein 12", *regeln)[0] is None


def test_regel_mit_klasse_gewinnt_gegen_regel_ohne_klasse():
    regeln = [regel("X 1", "Stein"), regel("X 2", "Stein", "IfcKerb")]
    assert ordne("IfcKerb", "Stein 12", *regeln)[0] == "X 2"
    assert ordne("IfcCourse", "Stein 12", *regeln)[0] == "X 1"


def test_ohne_stichwort_entscheidet_die_klasse_mit_hinweis():
    regeln = [regel("X 1", "Stein"), regel("X 2", klasse="IfcCourse")]
    assert ordne("IfcCourse", "Unbekannt", *regeln) == ("X 2", "Klasse", 1)
    assert ordne("IfcCourse", "Stein 12", *regeln)[0] == "X 1"      # Stichwort geht vor
