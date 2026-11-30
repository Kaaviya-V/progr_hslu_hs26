"""IFC-Gesamtmodell Version 2: Fachmodelle zusammenfuehren und mit den KOSTRA-Ergebnissen anreichern.

1. Alle Fachmodelle in eine neue Datei kopieren, unter EINEM IfcProject.
   GUIDs bleiben unveraendert; die Originaldateien werden nie veraendert.
2. Jedes Bauteil bekommt das Property-Set Pset_KOSTRA (Element, Position, Status, Menge, Kosten ...).
3. Das eBKP-T-Element wird als IfcClassificationReference zugewiesen.

Herkunft sichtbar: Pset_KOSTRA.fachmodell / quelldatei, und die obersten Raumelemente
(z.B. IfcRoad «Gimenenstrasse») bekommen das Fachmodell im Namen: «Gimenenstrasse (TRAS)».
Version 1: export/Z_ifc_writer_v1.py
"""

from pathlib import Path

import ifcopenshell
import ifcopenshell.api.classification
import ifcopenshell.api.pset
import ifcopenshell.util.element
import pandas as pd

PSET_NAME = "Pset_KOSTRA"
KLASSIFIKATION = "eBKP-T"
KLASSIFIKATION_BEISPIEL = "KOSTRA Platzhalter (kein eBKP-T)"

# Eigenschaften in Pset_KOSTRA, zugleich Spalten der Bauteiltabelle (ausser quelldatei und hinweis)
TEXTE = ["status", "ebkp_element", "ebkp_bezeichnung", "element_ueber", "typ_merkmal", "position",
         "bezeichnung", "mengenart", "einheit", "mengenquelle", "ersatzfelder", "fachmodell"]
ZAHLEN = ["menge", "einheitspreis", "kosten"]


# ------------------------------------------------------------------ 1 Zusammenfuehren

def _ersetze_ueberall(datei, alt, neu):
    """Haengt alle Verweise auf alt (z.B. ein Projekt) auf neu um."""
    for verweis in datei.get_inverse(alt):
        ifcopenshell.util.element.replace_attribute(verweis, alt, neu)


def _passender_kontext(kontext, haupt_kontexte):
    """Sucht im Hauptprojekt den Darstellungskontext mit gleicher Art (Model/Plan, Body/Axis ...)."""
    for kandidat in haupt_kontexte:
        if (kandidat.is_a() == kontext.is_a()
                and kandidat.ContextType == kontext.ContextType
                and kandidat.ContextIdentifier == kontext.ContextIdentifier
                and getattr(kandidat, "TargetView", None) == getattr(kontext, "TargetView", None)):
            return kandidat
    return None


def _haenge_projekt_um(ziel, haupt, projekt):
    """Verschiebt alles vom zusaetzlichen Projekt ins Hauptprojekt und loescht es danach."""
    # Darstellungskontexte: gleiche Kontexte zusammenlegen, damit es pro Art nur einen gibt
    haupt_kontexte = ziel.by_type("IfcGeometricRepresentationContext")
    haupt_kontexte = [k for k in haupt_kontexte if _gehoert_zu(k, haupt)]
    for kontext in [k for k in ziel.by_type("IfcGeometricRepresentationContext") if _gehoert_zu(k, projekt)]:
        ersatz = _passender_kontext(kontext, haupt_kontexte)
        if ersatz is not None:
            _ersetze_ueberall(ziel, kontext, ersatz)
            ziel.remove(kontext)

    einheiten = projekt.UnitsInContext
    _ersetze_ueberall(ziel, projekt, haupt)   # Aggregation, Klassifikation, Deklarationen
    ziel.remove(projekt)
    if einheiten is not None and ziel.get_total_inverses(einheiten) == 0:
        ziel.remove(einheiten)


def _gehoert_zu(kontext, projekt):
    """True, wenn ein (Unter-)Kontext zu diesem Projekt gehoert."""
    while kontext.is_a("IfcGeometricRepresentationSubContext"):
        kontext = kontext.ParentContext
    return kontext in (projekt.RepresentationContexts or ())


def _markiere_herkunft(ziel, projekt_vorher, fachmodell):
    """Haengt den Fachmodell-Namen an die obersten Raumelemente dieses Modells an."""
    for beziehung in projekt_vorher.IsDecomposedBy:
        for element in beziehung.RelatedObjects:
            element.Name = f"{element.Name} ({fachmodell})"


def fuehre_modelle_zusammen(modelle):
    """Kopiert mehrere IFC-Modelle in eine neue Datei unter einem gemeinsamen IfcProject.

    modelle: Liste von (dateiname, ifcopenshell.file)
    Das erste Projekt bleibt das Hauptprojekt, die anderen werden darin eingehaengt.
    """
    ziel = ifcopenshell.file(schema=modelle[0][1].schema)
    haupt = None

    for dateiname, modell in modelle:
        fachmodell = Path(dateiname).stem.split("_")[-1]
        for element in modell:
            ziel.add(element)          # kopiert das Element mit allem, worauf es verweist
        projekt = ziel.by_guid(modell.by_type("IfcProject")[0].GlobalId)
        _markiere_herkunft(ziel, projekt, fachmodell)

        if haupt is None:
            haupt = projekt
        else:
            _haenge_projekt_um(ziel, haupt, projekt)

    _entferne_doppelte_programme(ziel)
    return ziel


def _entferne_doppelte_programme(ziel):
    """Jede Datei bringt ihr IfcApplication («Civil 3D 2026») mit; IFC erlaubt es nur einmal."""
    erstes = {}
    for programm in ziel.by_type("IfcApplication"):
        if programm.ApplicationIdentifier in erstes:
            _ersetze_ueberall(ziel, programm, erstes[programm.ApplicationIdentifier])
            ziel.remove(programm)
        else:
            erstes[programm.ApplicationIdentifier] = programm


# ------------------------------------------------------------------ 2 Pset_KOSTRA

def kostra_eigenschaften(bauteil):
    """Die Eigenschaften fuer Pset_KOSTRA eines Bauteils. Leere werden weggelassen:
    Ein Bauteil ohne Preis hat also keine Kosten (nicht 0), der Grund steht in status und hinweis.
    """
    eigenschaften = {}
    for name in TEXTE:
        wert = bauteil.get(name)
        if isinstance(wert, str) and wert:
            eigenschaften[name] = wert
    if isinstance(bauteil.get("position"), str):      # ohne Position gibt es keine massgebende Menge
        for name in ZAHLEN:
            wert = bauteil.get(name)
            if pd.notna(wert):
                eigenschaften[name] = float(wert)     # immer Kommazahl, sonst mal IfcInteger, mal IfcReal
        if pd.isna(bauteil.get("einheitspreis")):
            eigenschaften["hinweis"] = "Kein Einheitspreis in der Vorlage"
        elif bauteil["menge"] == 0:
            eigenschaften["hinweis"] = f"Menge in {bauteil['mengenart']} ist 0, Kosten 0"
    elif not isinstance(bauteil.get("ebkp_element"), str):
        eigenschaften["hinweis"] = "Kein Element gefunden"
    else:
        eigenschaften["hinweis"] = "Keine passende Position in der Vorlage"
    eigenschaften["quelldatei"] = bauteil["datei"]
    return eigenschaften


def _entferne_altes_pset(ziel, element):
    """Entfernt ein Pset_KOSTRA aus einem frueheren Lauf, sonst blieben dessen Werte teilweise stehen."""
    for beziehung in getattr(element, "IsDefinedBy", ()):
        if beziehung.is_a("IfcRelDefinesByProperties"):
            pset = beziehung.RelatingPropertyDefinition
            if pset.is_a("IfcPropertySet") and pset.Name == PSET_NAME:
                ifcopenshell.api.pset.remove_pset(ziel, product=element, pset=pset)


def ergaenze_pset(ziel, bauteile):
    """Haengt jedem Bauteil Pset_KOSTRA an."""
    for _, bauteil in bauteile.iterrows():
        element = ziel.by_guid(bauteil["guid"])
        _entferne_altes_pset(ziel, element)
        pset = ifcopenshell.api.pset.add_pset(ziel, product=element, name=PSET_NAME)
        ifcopenshell.api.pset.edit_pset(ziel, pset=pset, properties=kostra_eigenschaften(bauteil))


# ------------------------------------------------------------------ 3 Klassifikation

def ergaenze_klassifikation(ziel, bauteile, name=KLASSIFIKATION):
    """Weist jedem Bauteil sein eBKP-T-Element als IfcClassificationReference zu (je Element eine)."""
    # Klassifikation aus einem frueheren Lauf entfernen (Gesamtmodell nochmals als Eingabe)
    for alt in ziel.by_type("IfcClassification"):
        if alt.Name in (KLASSIFIKATION, KLASSIFIKATION_BEISPIEL):
            ifcopenshell.api.classification.remove_classification(ziel, classification=alt)
    mit_element = bauteile[bauteile["ebkp_element"].notna()]
    if mit_element.empty:
        return
    klassifikation = ifcopenshell.api.classification.add_classification(ziel, classification=name)
    for code, teile in mit_element.groupby("ebkp_element"):
        ifcopenshell.api.classification.add_reference(
            ziel, products=[ziel.by_guid(guid) for guid in teile["guid"]], identification=code,
            name=teile["ebkp_bezeichnung"].iloc[0], classification=klassifikation)


# ------------------------------------------------------------------ Alles zusammen

def oeffne_ifc(dateien):
    """Oeffnet Pfade oder hochgeladene Dateien (Streamlit, haben getvalue): Liste von (dateiname, modell)."""
    modelle = []
    for datei in dateien:
        if hasattr(datei, "getvalue"):
            # errors="replace" wie beim Einlesen in ifc_reader
            text = datei.getvalue().decode("utf-8", errors="replace")
            modelle.append((datei.name, ifcopenshell.file.from_string(text)))
        else:
            modelle.append((Path(datei).name, ifcopenshell.open(str(datei))))
    return modelle


def schreibe_gesamtmodell(modelle, bauteile, beispiel=False, ziel=None):
    """Erstellt das Gesamtmodell.

    modelle:  Liste von (dateiname, modell) aus oeffne_ifc
    bauteile: kosten["bauteile"] aus berechne_kosten_v2
    beispiel: True bei der Beispiel-Zuordnung, dann heisst die Klassifikation nicht «eBKP-T»
    ziel:     Pfad zum Speichern; None -> Inhalt als Bytes zurueck
    """
    gesamt = fuehre_modelle_zusammen(modelle)
    ergaenze_pset(gesamt, bauteile)
    ergaenze_klassifikation(gesamt, bauteile, KLASSIFIKATION_BEISPIEL if beispiel else KLASSIFIKATION)
    if ziel is None:
        return gesamt.to_string().encode("utf-8")
    gesamt.write(str(ziel))
    return None
