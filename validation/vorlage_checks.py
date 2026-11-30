"""Ausgefuellte Preisvorlage pruefen, bevor gerechnet wird.

Meldungen im Format von model_checks (schwere, pruefung, guid, fachmodell, meldung),
dazu position und excel_zeile, damit man die Stelle in der Vorlage findet.
Fehler sperren die Berechnung, Hinweise nicht.
"""

import pandas as pd

from export.preisvorlage import MENGENARTEN
from mapping.position import MENGENSPALTEN, ordne_positionen, vergleichstext
from validation.model_checks import FEHLER, HINWEIS, MELDUNG_SPALTEN

SPALTEN = MELDUNG_SPALTEN + ["position", "excel_zeile"]

# Spalten, ohne die nicht gerechnet werden kann: interner Name -> Spaltenkopf in Excel
PFLICHTSPALTEN = {
    "position": "Position",
    "ebkp_element": "Element",
    "ebkp_bezeichnung": "Element-Bezeichnung",
    "ifc_klasse": "IFC-Klasse",
    "typ_merkmal": "Typ-Merkmal",
    "bezeichnung": "Bezeichnung",
    "mengenart": "Mengenart",
    "einheitspreis": "Einheitspreis (CHF)",
}


def _allgemein(schwere, pruefung, text):
    """Meldung zur ganzen Vorlage (ohne Zeile und ohne Bauteil)."""
    return {"schwere": schwere, "pruefung": pruefung, "guid": None, "fachmodell": None, "meldung": text,
            "position": None, "excel_zeile": None}


def _zu_position(schwere, pruefung, position, text):
    """Meldung zu einer Zeile der Vorlage (ohne Bauteil)."""
    return {"schwere": schwere, "pruefung": pruefung, "guid": None, "fachmodell": None, "meldung": text,
            "position": position.get("position"), "excel_zeile": position["excel_zeile"]}


def _zu_bauteil(schwere, pruefung, bauteil, text):
    """Meldung zu einem Bauteil (mit GUID)."""
    return {"schwere": schwere, "pruefung": pruefung, "guid": bauteil["guid"], "fachmodell": bauteil["fachmodell"],
            "meldung": text, "position": None, "excel_zeile": None}


def _name(position):
    """Kurzname einer Position fuer Meldungen, z.B. «X 1.2.102 (X 1.2 / IfcKerb / 4.21)»."""
    teile = " / ".join(t for t in [position["ebkp_element"], position["ifc_klasse"], position["typ_merkmal"]] if t)
    return f"{position.get('position') or 'ohne Nummer'} ({teile})"


def pruefe_spalten(vorlage):
    """Fehler fuer jede fehlende Pflichtspalte."""
    return [{"schwere": FEHLER, "pruefung": "Spalten", "guid": None, "fachmodell": None,
             "meldung": f"Spalte «{kopf}» fehlt im Blatt «Positionen» (Spaltenköpfe in Zeile 4)",
             "position": None, "excel_zeile": 4}
            for spalte, kopf in PFLICHTSPALTEN.items() if spalte not in vorlage.columns]


def _doppelte_zeilen(vorlage):
    """Zeilen (Index), deren Kombination weiter oben schon vorkommt."""
    schluessel = pd.Series(list(zip(vorlage["ebkp_element"], vorlage["ifc_klasse"],
                                    vorlage["typ_merkmal"].map(vergleichstext))), index=vorlage.index)
    return set(vorlage.index[schluessel.duplicated(keep="first")])


def pruefe_doppelte(vorlage):
    """Fehler: dieselbe Kombination Element + IFC-Klasse + Typ-Merkmal mehrfach."""
    meldungen = []
    schluessel = list(zip(vorlage["ebkp_element"], vorlage["ifc_klasse"], vorlage["typ_merkmal"].map(vergleichstext)))
    for zeile in sorted(_doppelte_zeilen(vorlage)):
        position = vorlage.loc[zeile]
        erste = vorlage.loc[schluessel.index(schluessel[zeile])]
        meldungen.append(_zu_position(FEHLER, "Doppelte Position", position,
                                      f"{_name(position)}: gleiche Kombination wie Zeile {erste['excel_zeile']}"))
    return meldungen


def pruefe_mengenart(vorlage):
    """Fehler: Mengenart ist nicht Stück, Länge, Fläche oder Volumen."""
    meldungen = []
    for _, position in vorlage[~vorlage["mengenart"].isin(MENGENARTEN)].iterrows():
        meldungen.append(_zu_position(FEHLER, "Mengenart", position,
                                      f"{_name(position)}: Mengenart «{position['mengenart']}» ungültig "
                                      f"(erlaubt: {', '.join(MENGENARTEN)})"))
    return meldungen


def pruefe_preise(vorlage):
    """Hinweis «ohne Preis»: Einheitspreis leer, keine Zahl oder nicht groesser als 0."""
    meldungen = []
    for _, position in vorlage.iterrows():
        preis = position["einheitspreis"]
        if pd.notna(preis) and preis > 0:
            continue
        if position["einheitspreis_text"] == "":
            grund = "Einheitspreis leer"
        elif pd.isna(preis):
            grund = f"Einheitspreis «{position['einheitspreis_text']}» ist keine Zahl"
        else:
            grund = f"Einheitspreis {preis:g} ist nicht grösser als 0"
        meldungen.append(_zu_position(HINWEIS, "ohne Preis", position, f"{_name(position)}: {grund}"))
    return meldungen


def pruefe_abgleich(vorlage, bauteile):
    """Vergleicht Vorlage und Modell ueber die Kombination.

    - Bauteil ohne exakte Position (anderer Modellstand): Hinweis, «geschätzt» bei Rueckfallposition, sonst «ohne Preis»
    - Position ohne Bauteil im Modell: Hinweis
    - Massgebende Menge 0 (Summe der Bauteile in der gewaehlten Mengenart): Hinweis
    """
    meldungen = []
    zugeordnet = ordne_positionen(bauteile[bauteile["ebkp_element"].notna()], vorlage)

    # Passt die Vorlage ueberhaupt? Sonst waere das Total 0 und der Grund kaum zu erkennen
    ohne_position = int(zugeordnet["zuordnung_art"].isna().sum())
    if len(zugeordnet) and ohne_position == len(zugeordnet):
        text = ("Die Vorlage passt nicht zum Modell: Kein einziges Bauteil hat darin eine Position. "
                "Gehört sie zu einem anderen Projekt oder wurde sie mit einer anderen Zuordnung erzeugt?")
        return [_allgemein(FEHLER, "Vorlage passt nicht", text)]
    if ohne_position > len(zugeordnet) / 2:
        text = (f"{ohne_position} von {len(zugeordnet)} Bauteilen haben keine Position in der Vorlage. "
                "Gehört sie zu diesem Modellstand?")
        meldungen.append(_allgemein(HINWEIS, "Vorlage passt nicht", text))

    for _, bauteil in zugeordnet[zugeordnet["zuordnung_art"] != "exakt"].iterrows():
        kombination = f"{bauteil['ebkp_element']} / {bauteil['klasse']} / {bauteil['typ_merkmal']}"
        if bauteil["zuordnung_art"] == "Rückfall":
            ziel = vorlage.loc[bauteil["vorlage_zeile"]]
            folge = f"geschätzt über Rückfallposition {_name(ziel)}"
        else:
            folge = "ohne Preis"
        meldungen.append(_zu_bauteil(HINWEIS, "Kombination fehlt", bauteil,
                                     f"{bauteil['klasse']} «{bauteil['name']}»: Kombination {kombination} "
                                     f"nicht in der Vorlage → {folge}"))

    doppelte = _doppelte_zeilen(vorlage)
    for zeile, position in vorlage.iterrows():
        teile = zugeordnet[zugeordnet["vorlage_zeile"] == zeile]
        if teile.empty and zeile in doppelte:
            continue        # schon als doppelte Position gemeldet, keine Folgemeldung
        if teile.empty:
            meldungen.append(_zu_position(HINWEIS, "Position ohne Bauteil", position,
                                          f"{_name(position)}: kein Bauteil im Modell"))
            continue
        spalte = MENGENSPALTEN.get(position["mengenart"])
        if spalte is not None and not teile[spalte].fillna(0).sum() > 0:
            meldungen.append(_zu_position(HINWEIS, "Menge 0", position,
                                          f"{_name(position)}: Menge in {position['mengenart']} ist 0 "
                                          f"({len(teile)} Bauteile) – Kosten 0, Mengenart prüfen"))
    return meldungen


def pruefe_vorlage(vorlage, bauteile):
    """Fuehrt alle Pruefungen aus und gibt eine Tabelle mit allen Meldungen zurueck.

    vorlage:  aus export/preisvorlage.py lese_preisvorlage
    bauteile: Bauteiltabelle mit ebkp_element und typ_merkmal (mapping/element.py, mapping/position.py)
    Fehlen Pflichtspalten, wird nur das gemeldet (die anderen Pruefungen waeren sinnlos).
    """
    meldungen = pruefe_spalten(vorlage)
    if not meldungen:
        meldungen += pruefe_doppelte(vorlage)
        meldungen += pruefe_mengenart(vorlage)
        meldungen += pruefe_preise(vorlage)
        meldungen += pruefe_abgleich(vorlage, bauteile)
    meldungen = pd.DataFrame(meldungen, columns=SPALTEN)
    meldungen["excel_zeile"] = meldungen["excel_zeile"].astype("Int64")   # ganze Zahl, leer erlaubt
    return meldungen


if __name__ == "__main__":
    # Test im Terminal: python -m validation.vorlage_checks
    import sys

    from export.preisvorlage import lese_preisvorlage
    from importers.ifc_reader import lese_alle_ifc
    from importers.zuordnung_reader import lese_zuordnung
    from mapping.element import ordne_elemente
    from mapping.position import bestimme_typ_merkmal

    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 120)
    datei = sys.argv[1] if len(sys.argv) > 1 else "daten/test/Preisvorlage_25.011_Test.xlsx"

    zuordnung = lese_zuordnung()
    bauteile = lese_alle_ifc("daten", zuordnung["einstellungen"])
    bauteile, _ = ordne_elemente(bauteile, zuordnung["elemente"])
    bauteile = bestimme_typ_merkmal(bauteile, zuordnung["typ_schluessel"])

    vorlage = lese_preisvorlage(datei)
    meldungen = pruefe_vorlage(vorlage, bauteile)
    print(f"Vorlage: {datei}, {len(vorlage)} Positionen")
    print("Fehler:", (meldungen["schwere"] == FEHLER).sum(),
          "| ohne Preis:", (meldungen["pruefung"] == "ohne Preis").sum(),
          "| Hinweise gesamt:", (meldungen["schwere"] == HINWEIS).sum())
    print(meldungen[["schwere", "pruefung", "excel_zeile", "meldung"]].to_string(index=False))
