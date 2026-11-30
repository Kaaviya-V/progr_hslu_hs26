"""Ersatzquellen: fehlende neutrale Felder aus der IFC-Hierarchie ergaenzen.

So funktioniert das Programm auch mit Modellen ohne GoBau-Property-Sets.
Reihenfolge je Feld: zuerst der Wert aus den Einstellungen (z.B. GoBau_Struktur),
fehlt er, die Ersatzquelle aus dem IFC:

    bereich        Name des obersten uebergeordneten IfcRoadPart      (ifc_bereich)
    bauteilgruppe  Name des direkt uebergeordneten IfcRoadPart       (ifc_bauteilgruppe)
    typ_schicht    Randsteine: Name der IfcElementAssembly           (ifc_baugruppe)
                   sonst (Schichten usw.): Bauteilname               (name)
    element        Bauteilname                                       (name)

Die Spalte ersatzfelder zeigt je Bauteil, welche Felder aus einer Ersatzquelle stammen,
damit man sieht, wo das Modell keine eigene Angabe hatte.
"""

import pandas as pd


def _ersatz_typ_schicht(bauteil):
    """Randsteine liegen in einer IfcElementAssembly (Typ), alle anderen nehmen den Bauteilnamen."""
    if pd.notna(bauteil["ifc_baugruppe"]):
        return bauteil["ifc_baugruppe"]
    return bauteil["name"]


def ersatzwerte(bauteile):
    """Gibt fuer jedes neutrale Feld die Ersatzwerte aus der IFC-Hierarchie zurueck."""
    return pd.DataFrame({
        "bereich": bauteile["ifc_bereich"],
        "bauteilgruppe": bauteile["ifc_bauteilgruppe"],
        "typ_schicht": bauteile.apply(_ersatz_typ_schicht, axis=1),
        "element": bauteile["name"],
    }, index=bauteile.index)


def ergaenze_felder(bauteile, felder=("bereich", "bauteilgruppe", "typ_schicht", "element")):
    """Fuellt leere neutrale Felder mit den Ersatzwerten und merkt sich, welche ersetzt wurden.

    felder: welche Felder ergaenzt werden duerfen (Standard: alle vier).
    """
    bauteile = bauteile.copy()
    ersatz = ersatzwerte(bauteile)
    ersetzt = pd.Series("", index=bauteile.index)

    for feld in felder:
        fehlt = bauteile[feld].isna() & ersatz[feld].notna()
        bauteile.loc[fehlt, feld] = ersatz.loc[fehlt, feld]
        ersetzt[fehlt] += ", " + feld

    bauteile["ersatzfelder"] = ersetzt.str.lstrip(", ").replace("", None)
    return bauteile


if __name__ == "__main__":
    # Test im Terminal: python -m importers.sources
    # Ohne GoBau_Struktur (Property-Set absichtlich falsch benannt) muss dasselbe Element herauskommen.
    from importers.ifc_reader import lese_alle_ifc
    from importers.zuordnung_reader import lese_zuordnung
    from mapping.element import ordne_elemente

    zuordnung = lese_zuordnung()
    einstellungen = zuordnung["einstellungen"]
    ohne = {"felder": {feld: ("GIBT_ES_NICHT", name) for feld, (_, name) in einstellungen["felder"].items()},
            "mengen": einstellungen["mengen"]}

    mit_gobau, _ = ordne_elemente(lese_alle_ifc("daten", einstellungen), zuordnung["elemente"])
    ohne_gobau, _ = ordne_elemente(lese_alle_ifc("daten", ohne), zuordnung["elemente"])
    print("Mit GoBau, Felder aus Ersatzquelle: ", mit_gobau["ersatzfelder"].value_counts().to_dict())
    print("Ohne GoBau, Felder aus Ersatzquelle:", ohne_gobau["ersatzfelder"].value_counts().to_dict())
    gleich = mit_gobau["ebkp_element"] == ohne_gobau["ebkp_element"]
    print(f"Gleiches Element ohne GoBau: {gleich.sum()} von {len(gleich)}")
    spalten = ["fachmodell", "klasse", "name", "bauteilgruppe", "ebkp_element"]
    print(ohne_gobau.loc[~gleich, spalten].drop_duplicates().to_string())
