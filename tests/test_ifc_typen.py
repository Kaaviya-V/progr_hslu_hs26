"""IFC-Typ (PredefinedType) und IFC-Typobjekt: lesen, Regeln pruefen, zuordnen.

Das kleine IFC-Modell entsteht im Arbeitsspeicher, die Zuordnung ist erfunden.
Der Test laeuft darum ohne die echten Modelle und ohne eBKP-T-Codes.
"""

import ifcopenshell
import ifcopenshell.api
import pytest

from importers import ifc_reader
from importers.zuordnung_reader import lese_zuordnung
from mapping.element import ordne_elemente
from tests.test_pipeline import zuordnung
from validation.model_checks import FEHLER, HINWEIS

# Property-Sets, die es im Testmodell nicht gibt: wie ein Modell ohne GoBau
EINSTELLUNGEN = {
    "felder": {feld: ("GibtEsNicht", feld) for feld in ["bereich", "bauteilgruppe", "typ_schicht", "element"]},
    "mengen": {menge: ("GibtEsNicht", menge) for menge in ["anzahl", "laenge", "flaeche", "volumen"]},
}

KOPF_TYP, KOPF_TYPOBJEKT = "IFC-Typ (PredefinedType)", "IFC-Typobjekt"


@pytest.fixture
def bauteile(monkeypatch):
    """Bauteiltabelle des Testmodells, Index = Name des Bauteils."""
    # Das Testmodell hat keine Geometrie: Mengenberechnung ausschalten
    monkeypatch.setattr(ifc_reader, "ergaenze_mengen", lambda tabelle, modell: tabelle)
    modell = ifcopenshell.file(schema="IFC4X3")

    def neu(klasse, name, typ=None, **attribute):
        objekt = ifcopenshell.api.run("root.create_entity", modell, ifc_class=klasse, name=name)
        objekt.PredefinedType = typ
        for attribut, wert in attribute.items():
            setattr(objekt, attribut, wert)
        return objekt

    def weise_typ_zu(bauteil, typobjekt):
        ifcopenshell.api.run("type.assign_type", modell, related_objects=[bauteil], relating_type=typobjekt)

    ifcopenshell.api.run("root.create_entity", modell, ifc_class="IfcProject", name="Test")
    neu("IfcCourse", "Belag", "PAVEMENT")
    neu("IfcCourse", "Eigener Typ", "USERDEFINED", ObjectType="Fundation")
    neu("IfcCourse", "Ohne Typ")
    neu("IfcCourse", "Nicht definiert", "NOTDEFINED")
    weise_typ_zu(neu("IfcKerb", "Stein"), neu("IfcKerbType", "Randstein RN 15", "NOTDEFINED"))
    weise_typ_zu(neu("IfcCourse", "Geerbt"), neu("IfcCourseType", "Schicht A", "USERDEFINED", ElementType="Planie"))

    return ifc_reader._lese_bauteile(modell, "a_TEST.ifc", EINSTELLUNGEN).set_index("name", drop=False)


def lese_regeln(*regeln, mit_spalten=True):
    """Blatt «Elemente» nur mit diesen Regeln, gelesen und geprueft wie im Programm.

    Eine Regel ist ein Dictionary mit stichwort, klasse, typ, typobjekt (alle freiwillig) und element.
    """
    def schreibe(mappe):
        blatt = mappe["Elemente"]
        blatt.delete_rows(5, blatt.max_row)
        if mit_spalten:
            blatt["G4"], blatt["H4"] = KOPF_TYP, KOPF_TYPOBJEKT
        for zeile, regel in enumerate(regeln, start=5):
            werte = [regel.get("stichwort"), None, regel.get("klasse"), regel["element"], f"Bez {regel['element']}",
                     None, regel.get("typ"), regel.get("typobjekt")]
            for spalte, wert in enumerate(werte, start=1):
                blatt.cell(zeile, spalte).value = wert
    return lese_zuordnung(zuordnung(schreibe))["elemente"]


def elemente_je_bauteil(bauteile, *regeln, **optionen):
    """Ordnet zu und gibt {Name: Element} zurueck, nur fuer Bauteile mit Element."""
    ergebnis, _ = ordne_elemente(bauteile, lese_regeln(*regeln, **optionen))
    return ergebnis["ebkp_element"].dropna().to_dict()


# ------------------------------------------------------------------ Lesen aus dem IFC

@pytest.mark.parametrize("name, ifc_typ, typobjekt", [
    ("Belag", "PAVEMENT", None),
    ("Eigener Typ", "Fundation", None),         # USERDEFINED -> Text aus ObjectType
    ("Ohne Typ", None, None),
    ("Nicht definiert", None, None),            # NOTDEFINED -> leer
    ("Stein", None, "Randstein RN 15"),
    ("Geerbt", "Planie", "Schicht A"),          # Typ vom Typobjekt, Text aus ElementType
])
def test_typen_gelesen(bauteile, name, ifc_typ, typobjekt):
    zeile = bauteile.loc[name]
    assert (zeile["ifc_typ"], zeile["ifc_typobjekt"]) == (ifc_typ, typobjekt)


# ------------------------------------------------------------------ Zuordnen

def test_regel_nach_ifc_typ_gross_klein_egal(bauteile):
    assert elemente_je_bauteil(bauteile, {"typ": "pavement", "element": "X 1"}) == {"Belag": "X 1"}


def test_ifc_typ_muss_ganz_gleich_sein(bauteile):
    assert elemente_je_bauteil(bauteile, {"typ": "PAVE", "element": "X 1"}) == {}


def test_regel_nach_typobjekt_enthaelt(bauteile):
    assert elemente_je_bauteil(bauteile, {"typobjekt": "rn 15", "element": "X 1"}) == {"Stein": "X 1"}


def test_typ_vor_klasse(bauteile):
    zugeordnet = elemente_je_bauteil(bauteile, {"klasse": "IfcCourse", "element": "X 1"},
                                     {"typ": "PAVEMENT", "element": "X 2"})
    assert zugeordnet == {"Belag": "X 2", "Eigener Typ": "X 1", "Ohne Typ": "X 1",
                          "Nicht definiert": "X 1", "Geerbt": "X 1"}


def test_stichwort_vor_typ_und_typ_verfeinert(bauteile):
    stichwort, typ = {"stichwort": "Belag", "element": "X 1"}, {"typ": "PAVEMENT", "element": "X 2"}
    beides = {"stichwort": "Belag", "typ": "PAVEMENT", "element": "X 3"}
    assert elemente_je_bauteil(bauteile, typ, stichwort) == {"Belag": "X 1"}
    assert elemente_je_bauteil(bauteile, typ, stichwort, beides) == {"Belag": "X 3"}


def test_gleich_gute_regeln_sind_konflikt(bauteile):
    regeln = lese_regeln({"typ": "Planie", "element": "X 1"}, {"typobjekt": "Schicht A", "element": "X 2"})
    ergebnis, meldungen = ordne_elemente(bauteile.loc[["Geerbt"]], regeln)
    assert ergebnis["element_ueber"].tolist() == ["Konflikt"]
    assert meldungen["schwere"].tolist() == [FEHLER]


def test_ohne_typ_bleibt_ohne_element_mit_hinweis(bauteile):
    ergebnis, meldungen = ordne_elemente(bauteile.loc[["Ohne Typ"]], lese_regeln({"typ": "PAVEMENT", "element": "X 1"}))
    assert ergebnis["ebkp_element"].isna().all()
    assert meldungen["schwere"].tolist() == [HINWEIS]


# ------------------------------------------------------------------ Zuordnung ohne / mit neuen Spalten

def test_zuordnung_ohne_neue_spalten_wie_bisher(bauteile):
    regeln = [{"stichwort": "Belag", "element": "X 1"}, {"klasse": "IfcKerb", "element": "X 2"}]
    erwartet = {"Belag": "X 1", "Stein": "X 2"}
    assert elemente_je_bauteil(bauteile, *regeln, mit_spalten=False) == erwartet
    assert elemente_je_bauteil(bauteile, *regeln) == erwartet
    # auch ganz ohne die Spalten in Regeln und Bauteilen (aeltere Tabellen)
    spalten = ifc_reader.TYP_SPALTEN
    ergebnis, _ = ordne_elemente(bauteile.drop(columns=spalten), lese_regeln(*regeln).drop(columns=spalten))
    assert ergebnis["ebkp_element"].dropna().to_dict() == erwartet


@pytest.mark.parametrize("angabe", [{"typ": "PAVEMENT"}, {"typobjekt": "RN 15"}])
def test_regel_nur_mit_typangabe_ist_gueltig(angabe):
    assert len(lese_regeln({**angabe, "element": "X 1"})) == 1


def test_leere_und_widerspruechliche_regeln_gemeldet():
    with pytest.raises(ValueError, match="Zeile 5: weder Stichwort"):
        lese_regeln({"element": "X 1"})
    with pytest.raises(ValueError, match="Zeile 6: gleiche IFC-Angaben"):
        lese_regeln({"typ": "PAVEMENT", "element": "X 1"}, {"typ": "pavement", "element": "X 2"})
