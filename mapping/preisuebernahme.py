"""Preise aus einer frueheren, ausgefuellten Preisvorlage in die neue Vorlage uebernehmen.

Verglichen wird ueber die Kombination Element + IFC-Klasse + Typ-Merkmal, nie ueber die
Positionsnummer (die kann bei einem neuen Modellstand wechseln). Regeln:
- Einheitspreis und Mengenart werden nur zusammen uebernommen: Ein Preis pro m² ist fuer m³ falsch.
- Neue Kombinationen bleiben ohne Preis und werden markiert.
- Ein Rueckfallpreis (leeres Typ-Merkmal) wird nicht auf andere Typen kopiert,
  sonst wuerde aus «geschätzt» unbemerkt «Typ».
- Was nicht uebernommen werden kann, wird gemeldet.
"""

import pandas as pd

from mapping.position import MENGENSPALTEN, vergleichstext
from validation.model_checks import HINWEIS, MELDUNG_SPALTEN

SPALTEN = MELDUNG_SPALTEN + ["position", "excel_zeile"]
PRUEFUNG = "Preisübernahme"

# Werte der Spalte uebernahme
UEBERNOMMEN = "übernommen"
NEU = "neu"                          # Kombination gab es frueher nicht
OHNE_PREIS = "ohne Preis"            # gab es, aber ohne gueltigen Preis
NICHT_UEBERNOMMEN = "nicht übernommen"   # Mengenart ungueltig oder widersprechende Zeilen


def _schluessel(position, klasse=None):
    """Kombination einer Position zum Vergleichen; klasse ueberschreibt die IFC-Klasse."""
    klasse = position["ifc_klasse"] if klasse is None else klasse
    return vergleichstext(position["ebkp_element"]), klasse, vergleichstext(position["typ_merkmal"])


def _beurteile(zeilen):
    """Was laesst sich aus den frueheren Zeilen einer Kombination uebernehmen?

    Gibt (art, mengenart, preis, hinweis) zurueck. Mehrere Zeilen sind nur in Ordnung, wenn sie gleich sind.
    """
    gueltig = [(z["mengenart"], z["einheitspreis"] if pd.notna(z["einheitspreis"]) and z["einheitspreis"] > 0 else None)
               for z in zeilen]
    if len(set(gueltig)) > 1:
        return NICHT_UEBERNOMMEN, None, None, "frühere Vorlage hat widersprechende Zeilen"
    mengenart, preis = gueltig[0]
    if mengenart not in MENGENSPALTEN:
        return NICHT_UEBERNOMMEN, None, None, f"frühere Mengenart «{mengenart}» ungültig, Preis nicht übernommen"
    if preis is None:
        return OHNE_PREIS, mengenart, None, "in der früheren Vorlage ohne gültigen Preis"
    return UEBERNOMMEN, mengenart, preis, ""


def uebernehme_preise(positionen, fruehere):
    """Ergaenzt die vorgeschlagenen Positionen um Preise der frueheren Vorlage.

    positionen: aus mapping/position.py positionen_vorschlagen
    fruehere:   aus export/preisvorlage.py lese_preisvorlage
    Gibt (positionen, meldungen) zurueck. positionen ist eine Kopie mit den Spalten
    einheitspreis und uebernahme; mengenart und hinweis sind angepasst.
    """
    nachschlagen = {}
    for _, zeile in fruehere.iterrows():
        nachschlagen.setdefault(_schluessel(zeile), []).append(zeile)

    positionen = positionen.copy()
    preise, arten, mengenarten, hinweise, meldungen = [], [], [], [], []
    benutzt = set()
    for _, position in positionen.iterrows():
        # zuerst gleiche Klasse, dann eine fruehere Zeile mit leerer Klasse (= egal)
        schluessel = next((s for s in (_schluessel(position), _schluessel(position, "")) if s in nachschlagen), None)
        if schluessel is None:
            art, mengenart, preis, text = NEU, None, None, "neu: nicht in der früheren Vorlage"
        else:
            benutzt.add(schluessel)
            art, mengenart, preis, text = _beurteile(nachschlagen[schluessel])

        # Hinweise zum Mengenart-Vorschlag gelten nicht mehr, wenn die Mengenart uebernommen wurde
        alt = "" if mengenart else position["hinweis"]
        mengenart = mengenart or position["mengenart"]
        if art == UEBERNOMMEN and not position[MENGENSPALTEN[mengenart]] > 0:
            text = f"Menge in {mengenart} ist 0 (Mengenart aus früherer Vorlage)"
        preise.append(preis)
        arten.append(art)
        mengenarten.append(mengenart)
        hinweise.append("; ".join(t for t in [text, alt] if t))
        if text:
            meldungen.append({"schwere": HINWEIS, "pruefung": PRUEFUNG, "position": position["position"],
                              "meldung": f"{position['position']} «{position['bezeichnung']}»: {text}"})

    positionen["einheitspreis"] = pd.Series(preise, index=positionen.index, dtype=object)
    positionen["uebernahme"] = arten
    positionen["mengenart"] = mengenarten
    positionen["hinweis"] = hinweise

    for schluessel, zeilen in nachschlagen.items():
        if schluessel not in benutzt:
            zeile = zeilen[0]
            art = "Position" if zeile["typ_merkmal"] else "Rückfallposition"
            meldungen.append({"schwere": HINWEIS, "pruefung": PRUEFUNG, "excel_zeile": zeile["excel_zeile"],
                              "meldung": f"Frühere {art} «{zeile['bezeichnung'] or zeile['typ_merkmal']}» "
                                         "kommt im Modell nicht vor und ist nicht in der neuen Vorlage"})
    meldungen = pd.DataFrame(meldungen, columns=SPALTEN)
    meldungen["excel_zeile"] = meldungen["excel_zeile"].astype("Int64")
    return positionen, meldungen
