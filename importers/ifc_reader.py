"""IFC lesen: eine Zeile pro Bauteil mit GUID, Klasse, neutralen Feldern, Mengen und Hierarchie."""

from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element
import pandas as pd

from importers.geometry import ergaenze_mengen
from importers.sources import ergaenze_felder

# Woher die Werte kommen: neutrales Feld -> (Property-Set, Property-Name).
# Standard (GoBau); sobald eine eBKP-T-Liste geladen ist, gilt deren Blatt «Einstellungen».
EINSTELLUNGEN_STANDARD = {
    "felder": {
        "bereich": ("GoBau_Struktur", "Stufe_4"),
        "bauteilgruppe": ("GoBau_Struktur", "Stufe_5"),
        "typ_schicht": ("GoBau_Struktur", "Stufe_6"),
        "element": ("GoBau_Struktur", "Stufe_7"),
    },
    "mengen": {
        "anzahl": ("GoBau_Menge", "Anzahl (Stk.)"),
        "laenge": ("GoBau_Menge", "Länge (m)"),
        "flaeche": ("GoBau_Menge", "Fläche (m2)"),
        "volumen": ("GoBau_Menge", "Volumen (m3)"),
    },
}

# Diese Klassen sind keine eigenen Bauteile und werden nicht gezaehlt
IGNORIERTE_KLASSEN = ["IfcElementAssembly", "IfcAnnotation"]

HIERARCHIE_SPALTEN = ["ifc_bereich", "ifc_bauteilgruppe", "ifc_baugruppe"]

# Typ-Angaben direkt aus dem IFC (funktionieren auch ohne GoBau)
TYP_SPALTEN = ["ifc_typ", "ifc_typobjekt"]

# Begrenzungsbox, wie Civil 3D sie exportiert (fuer die Duplikat-Pruefung)
BEGRENZUNGSBOX = ("Properties", "Bounds")


def _bereinige(wert):
    """Entfernt Leerzeichen am Rand; leere Texte werden zu None."""
    if isinstance(wert, str):
        wert = wert.strip()
        if wert == "":
            return None
    return wert


def _vordefinierter_typ(objekt, benutzer_attribut):
    """Liest den PredefinedType, z.B. "PAVEMENT"; ohne brauchbare Angabe None.

    Bei USERDEFINED steht der eigene Text in einem anderen Attribut (benutzer_attribut):
    beim Bauteil in «ObjectType», beim Typobjekt in «ElementType».
    """
    # getattr mit None: nicht jede IFC-Klasse hat einen PredefinedType
    typ = _bereinige(getattr(objekt, "PredefinedType", None))
    if typ == "USERDEFINED":
        return _bereinige(getattr(objekt, benutzer_attribut, None))
    if typ == "NOTDEFINED":
        return None
    return typ


def _lese_ifc_typ(bauteil):
    """IFC-Typ und Name des Typobjekts. Hat das Bauteil keinen eigenen Typ, gilt der des Typobjekts."""
    typobjekt = ifcopenshell.util.element.get_type(bauteil)
    ifc_typ = _vordefinierter_typ(bauteil, "ObjectType")
    if ifc_typ is None and typobjekt is not None:
        ifc_typ = _vordefinierter_typ(typobjekt, "ElementType")
    return {
        "ifc_typ": ifc_typ,
        "ifc_typobjekt": _bereinige(typobjekt.Name) if typobjekt is not None else None,
    }


def _lese_hierarchie(bauteil):
    """Sucht die uebergeordneten IfcRoadPart und die IfcElementAssembly eines Bauteils."""
    roadparts = []
    baugruppe = None
    eltern = ifcopenshell.util.element.get_aggregate(bauteil) or ifcopenshell.util.element.get_container(bauteil)
    while eltern is not None:
        if eltern.is_a("IfcRoadPart"):
            roadparts.append(_bereinige(eltern.Name))
        elif eltern.is_a("IfcElementAssembly") and baugruppe is None:
            baugruppe = _bereinige(eltern.Name)
        eltern = ifcopenshell.util.element.get_aggregate(eltern) or ifcopenshell.util.element.get_container(eltern)

    return {
        # oberster IfcRoadPart = Bereich, direkt uebergeordneter = Bauteilgruppe
        "ifc_bereich": roadparts[-1] if roadparts else None,
        "ifc_bauteilgruppe": roadparts[0] if roadparts else None,
        "ifc_baugruppe": baugruppe,
    }


def lese_ifc(pfad, einstellungen=EINSTELLUNGEN_STANDARD):
    """Liest eine IFC-Datei und gibt eine Tabelle mit einer Zeile pro Bauteil zurueck."""
    pfad = Path(pfad)
    modell = ifcopenshell.open(str(pfad))
    return _lese_bauteile(modell, pfad.name, einstellungen)


def lese_hochgeladene_ifc(dateien, einstellungen=EINSTELLUNGEN_STANDARD):
    """Liest IFC-Dateien, die nur im Arbeitsspeicher liegen (z.B. Upload in Streamlit).

    Jede Datei braucht .name (Dateiname) und .getvalue() (Inhalt als Bytes).
    Ist eine Datei kein gueltiges IFC, gibt es einen ValueError mit verstaendlichem Text.
    """
    tabellen = []
    for datei in dateien:
        # errors="replace": einzelne falsch codierte Zeichen ersetzen statt abbrechen
        text = datei.getvalue().decode("utf-8", errors="replace")
        try:
            modell = ifcopenshell.file.from_string(text)
            # from_string meldet kaputte Dateien nicht immer sofort, erst beim ersten Zugriff
            hat_projekt = len(modell.by_type("IfcProject")) > 0
        except RuntimeError as fehler:
            raise ValueError(f"«{datei.name}» ist keine gültige IFC-Datei ({fehler}).") from fehler
        if not hat_projekt:
            raise ValueError(f"«{datei.name}» enthält kein IfcProject und ist kein vollständiges IFC-Modell.")
        tabellen.append(_lese_bauteile(modell, datei.name, einstellungen))
    return pd.concat(tabellen, ignore_index=True)


def _lese_bauteile(modell, dateiname, einstellungen):
    """Eine Zeile pro Bauteil eines geoeffneten IFC-Modells."""
    fachmodell = Path(dateiname).stem.split("_")[-1]  # "25.011_N_WKLN-EW" -> "WKLN-EW"

    zeilen = []
    for bauteil in modell.by_type("IfcElement"):
        if bauteil.is_a() in IGNORIERTE_KLASSEN:
            continue

        psets = ifcopenshell.util.element.get_psets(bauteil)

        zeile = {
            "datei": dateiname,
            "fachmodell": fachmodell,
            "guid": bauteil.GlobalId,
            "klasse": bauteil.is_a(),
            "name": _bereinige(bauteil.Name),
        }
        zeile.update(_lese_ifc_typ(bauteil))

        # Neutrale Felder aus dem eingestellten Property Set
        for feld, (pset_name, property_name) in einstellungen["felder"].items():
            zeile[feld] = _bereinige(psets.get(pset_name, {}).get(property_name))

        # Mengen; die Quelle merken wir uns, sobald mindestens eine Menge gefunden wurde
        mengenquelle = None
        for menge, (pset_name, property_name) in einstellungen["mengen"].items():
            wert = psets.get(pset_name, {}).get(property_name)
            zeile[menge] = wert
            if wert is not None:
                mengenquelle = pset_name
        zeile["mengenquelle"] = mengenquelle

        zeile.update(_lese_hierarchie(bauteil))
        zeile["begrenzungsbox"] = psets.get(BEGRENZUNGSBOX[0], {}).get(BEGRENZUNGSBOX[1])
        zeilen.append(zeile)

    spalten = ["datei", "fachmodell", "guid", "klasse", "name"] + TYP_SPALTEN
    spalten += list(einstellungen["felder"]) + list(einstellungen["mengen"])
    spalten += ["mengenquelle"] + HIERARCHIE_SPALTEN + ["begrenzungsbox"]
    # Fehlende Felder (z.B. ohne GoBau) aus der IFC-Hierarchie ergaenzen,
    # fehlende Mengen aus der Geometrie (nur Bauteile ohne Mengenquelle, sonst keine Wartezeit)
    bauteile = ergaenze_felder(pd.DataFrame(zeilen, columns=spalten))
    return ergaenze_mengen(bauteile, modell)


def lese_mehrere_ifc(pfade, einstellungen=EINSTELLUNGEN_STANDARD):
    """Liest eine oder mehrere IFC-Dateien und haengt die Tabellen untereinander."""
    if isinstance(pfade, (str, Path)):
        pfade = [pfade]
    tabellen = [lese_ifc(pfad, einstellungen) for pfad in pfade]
    return pd.concat(tabellen, ignore_index=True)


def lese_alle_ifc(ordner, einstellungen=EINSTELLUNGEN_STANDARD):
    """Liest alle IFC-Dateien eines Ordners."""
    return lese_mehrere_ifc(sorted(Path(ordner).glob("*.ifc")), einstellungen)


if __name__ == "__main__":
    # Test im Terminal: python -m importers.ifc_reader
    bauteile = lese_alle_ifc("daten")

    print("Anzahl Bauteile pro Fachmodell:")
    print(bauteile.groupby("fachmodell").size().to_string())
    print("Total:", len(bauteile), "(Soll: 852)")

    print("\nBauteile ohne Mengenquelle:", bauteile["mengenquelle"].isna().sum())
    # dropna=False: auch Bauteile ohne Typ mitzaehlen
    print("\nIFC-Typen und Typobjekte je Klasse:")
    print(bauteile.groupby(["klasse"] + TYP_SPALTEN, dropna=False).size().to_string())

    print("\nBeispielzeile:")
    print(bauteile.iloc[0].to_string())
