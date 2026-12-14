"""Stufe 2: Typ-Merkmal je Bauteil, spaeter Bauteil -> Position und Status.

Das Typ-Merkmal unterscheidet innerhalb eines eBKP-T-Elements die verschiedenen Typen,
z.B. bei Randabschlüssen die Randsteintypen «4.21», «4.22», «4.84 Übergang».
Je (Element, IFC-Klasse, Typ-Merkmal) gibt es in der Preisvorlage eine Position.
Die Regeln stehen im Blatt «Typ-Schlüssel» der Zuordnung (importers/zuordnung_reader.py).
"""

import re

import pandas as pd

from export.excel_texte import ohne_steuerzeichen

PASST_IMMER = "*"


def _text(wert):
    """Leerzeichen am Rand und doppelte Leerzeichen entfernen; leer/None -> "". Schreibweise bleibt."""
    if not isinstance(wert, str):
        return ""
    return " ".join(wert.split())


def _passt(regelwert, bauteilwert):
    """«*» oder leer passt immer, sonst muss der Wert exakt gleich sein."""
    return regelwert in (None, PASST_IMMER) or regelwert == bauteilwert


def _merkmal(bauteil, regel, muster):
    """Typ-Merkmal eines Bauteils nach einer Regel aus dem Blatt «Typ-Schlüssel».

    Gelesen wird das erste nicht leere Feld aus regel["felder"].
    Modus «muster»: Suchmuster anwenden, gefundene Gruppen mit Leerzeichen verbinden; kein Treffer -> "".
    Modus «enthält»: der bereinigte Text selbst ist das Merkmal.
    """
    text = next((_text(bauteil.get(feld)) for feld in regel["felder"] if _text(bauteil.get(feld))), "")
    if regel["modus"] == "muster":
        treffer = muster.search(text)
        if treffer is None:
            return ""
        return " ".join(gruppe for gruppe in treffer.groups() if gruppe)
    return text


def bestimme_typ_merkmal(bauteile, typ_schluessel):
    """Ergaenzt die Spalte typ_merkmal (braucht die Spalte ebkp_element aus mapping/element.py).

    typ_schluessel: zuordnung["typ_schluessel"] aus zuordnung_reader.
    Fuer jedes Bauteil gilt die erste Regel, deren Element und IFC-Klasse passen.
    Gibt eine Kopie der Bauteiltabelle zurueck.
    """
    # Suchmuster einmal vorbereiten (kompilieren); ein Tippfehler im Excel gibt eine klare Meldung
    regeln = []
    for _, regel in typ_schluessel.iterrows():
        muster = None
        if regel["modus"] == "muster":
            try:
                muster = re.compile(regel["suchmuster"] or "", flags=re.IGNORECASE)
            except re.error as fehler:
                raise ValueError(f"Typ-Schlüssel, Zeile {regel['excel_zeile']}: Suchmuster ungültig ({fehler}).") from fehler
        elif regel["modus"] != "enthält":
            raise ValueError(f"Typ-Schlüssel, Zeile {regel['excel_zeile']}: Modus «{regel['modus']}» unbekannt "
                             "(erlaubt: Muster, enthält).")
        regeln.append((regel, muster))

    merkmale = []
    for _, bauteil in bauteile.iterrows():
        merkmal = ""
        for regel, muster in regeln:
            if _passt(regel["ebkp_element"], bauteil["ebkp_element"]) and _passt(regel["ifc_klasse"], bauteil["klasse"]):
                merkmal = _merkmal(bauteil, regel, muster)
                break      # erste passende Regel gilt
        merkmale.append(merkmal)

    bauteile = bauteile.copy()
    bauteile["typ_merkmal"] = merkmale
    return bauteile


# Mengenart (Text in Excel) -> Mengenspalte der Bauteiltabelle, in der Reihenfolge fuer den Ersatz
MENGENSPALTEN = {"Länge": "laenge", "Fläche": "flaeche", "Volumen": "volumen", "Stück": "anzahl"}


def schlage_mengenart_vor(element, klasse, mengen, mengenart):
    """Mengenart fuer eine Position vorschlagen. Gibt (mengenart, hinweis) zurueck.

    mengen: Summen der Position, z.B. {"anzahl": 13, "laenge": 300.67, ...}
    mengenart: zuordnung["mengenart"] aus zuordnung_reader.
    Reihenfolge: Element + Klasse -> Element (Klasse «*») -> Klasse (Element «*»).
    Ist die Menge der vorgeschlagenen Art 0, gilt die erste Menge > 0 (Länge, Fläche, Volumen, Stück).
    """
    vorschlag = None
    for such_element, such_klasse in [(element, klasse), (element, PASST_IMMER), (PASST_IMMER, klasse)]:
        zeilen = mengenart[(mengenart["ebkp_element"] == such_element) & (mengenart["ifc_klasse"] == such_klasse)]
        if len(zeilen):
            vorschlag = zeilen.iloc[0]["mengenart"]
            break

    if vorschlag in MENGENSPALTEN and mengen[MENGENSPALTEN[vorschlag]] > 0:
        return vorschlag, ""
    for ersatz, spalte in MENGENSPALTEN.items():
        if mengen[spalte] > 0:
            if vorschlag:
                return ersatz, f"Vorschlag {vorschlag} hat Menge 0 → {ersatz}"
            return ersatz, f"keine Mengenart in der Zuordnung → {ersatz}"
    return vorschlag or "Stück", "keine Menge im Modell"


def positionen_vorschlagen(bauteile, mengenart):
    """Eine Position je (ebkp_element, klasse, typ_merkmal) mit summierten Mengen.

    bauteile: mit Spalten ebkp_element (mapping/element.py) und typ_merkmal (bestimme_typ_merkmal).
    Bauteile ohne Element kommen nicht in die Positionen (sondern ins Blatt «Ohne Element»).
    Nummern je Element fortlaufend ab 101, sortiert nach Klasse, dann Typ-Merkmal: «X 1.2.101», «X 1.2.102» …
    Gibt eine Tabelle mit einer Zeile je Position zurueck.
    """
    mit_element = bauteile[bauteile["ebkp_element"].notna()]
    gruppen = (mit_element
               .groupby(["ebkp_element", "ebkp_bezeichnung", "klasse", "typ_merkmal"], dropna=False)
               .agg(bauteile=("guid", "count"),
                    fachmodelle=("fachmodell", lambda werte: ", ".join(sorted(set(werte)))),
                    # Bauteile ohne Stichwort-Treffer, z.B. «Klasse» oder «IFC-Typ «PAVEMENT»»
                    nur_ueber=("element_ueber", lambda werte: ", ".join(
                        sorted({wert for wert in werte if not wert.startswith("Stichwort")}))),
                    anzahl=("anzahl", "sum"), laenge=("laenge", "sum"),
                    flaeche=("flaeche", "sum"), volumen=("volumen", "sum"))
               .reset_index()
               .sort_values(["ebkp_element", "klasse", "typ_merkmal"]))

    zeilen = []
    for element, teil in gruppen.groupby("ebkp_element", sort=False):
        for nummer, (_, gruppe) in enumerate(teil.iterrows(), start=101):
            art, hinweis = schlage_mengenart_vor(element, gruppe["klasse"], gruppe, mengenart)
            if gruppe["nur_ueber"]:
                hinweis = "; ".join(t for t in [hinweis, f"Element nur über {gruppe['nur_ueber']} – prüfen"] if t)
            zeilen.append({
                "position": f"{element}.{nummer}",
                "ebkp_element": element,
                "ebkp_bezeichnung": gruppe["ebkp_bezeichnung"],
                "ifc_klasse": gruppe["klasse"],
                "typ_merkmal": gruppe["typ_merkmal"],
                "bezeichnung": gruppe["typ_merkmal"] or gruppe["ebkp_bezeichnung"],
                "bauteile": gruppe["bauteile"],
                "fachmodelle": gruppe["fachmodelle"],
                "anzahl": gruppe["anzahl"], "laenge": gruppe["laenge"],
                "flaeche": gruppe["flaeche"], "volumen": gruppe["volumen"],
                "mengenart": art,
                "hinweis": hinweis,
            })
    return pd.DataFrame(zeilen)


def vergleichstext(wert):
    """Fuer Vergleiche: bereinigt und klein geschrieben; leer/None/NaN -> "".

    Steuerzeichen fallen weg, weil sie auch beim Schreiben der Vorlage nach Excel wegfallen.
    """
    if wert is None or (isinstance(wert, float) and pd.isna(wert)):
        return ""
    return " ".join(ohne_steuerzeichen(str(wert)).split()).lower()


def ordne_positionen(bauteile, vorlage):
    """Sucht fuer jedes Bauteil die Position in der (ausgefuellten) Vorlage.

    Schluessel ist die Kombination, nicht die Positionsnummer:
      - exakt:    gleiches ebkp_element, gleiche Klasse (leere Klasse in der Vorlage = egal), gleiches typ_merkmal
      - Rückfall: keine exakte Position, aber eine des Elements mit leerem Typ-Merkmal
    vorlage: Tabelle aus export/preisvorlage.py lese_preisvorlage.
    Gibt eine Kopie der Bauteile mit den Spalten vorlage_zeile (Index in der Vorlage oder None)
    und zuordnung_art («exakt», «Rückfall» oder None) zurueck.
    """
    # Nachschlagetabelle: (element, klasse, merkmal) -> Zeile der Vorlage; bei Doppelten gilt die erste
    nachschlagen = {}
    for zeile, position in vorlage.iterrows():
        schluessel = (position["ebkp_element"], position["ifc_klasse"], vergleichstext(position["typ_merkmal"]))
        nachschlagen.setdefault(schluessel, zeile)

    zeilen, arten = [], []
    for _, bauteil in bauteile.iterrows():
        element, klasse = bauteil["ebkp_element"], bauteil["klasse"]
        merkmal = vergleichstext(bauteil.get("typ_merkmal"))
        gefunden, art = None, None
        if isinstance(element, str):
            for such_merkmal, such_art in [(merkmal, "exakt"), ("", "Rückfall")]:
                for such_klasse in (klasse, ""):
                    gefunden = nachschlagen.get((element, such_klasse, such_merkmal))
                    if gefunden is not None:
                        art = such_art
                        break
                if gefunden is not None:
                    break
        zeilen.append(gefunden)
        arten.append(art)

    bauteile = bauteile.copy()
    # dtype=object: ganze Zahlen bleiben ganze Zahlen, fehlende bleiben None (sonst macht pandas 3.0 / NaN daraus)
    bauteile["vorlage_zeile"] = pd.Series(zeilen, index=bauteile.index, dtype=object)
    bauteile["zuordnung_art"] = pd.Series(arten, index=bauteile.index, dtype=object)
    return bauteile


# Status je Bauteil (CLAUDE.md «Stufe 2»)
STATUS_TYP = "Typ"                  # eigene Position mit Preis
STATUS_GESCHAETZT = "geschätzt"     # Rueckfallposition des Elements mit Preis
STATUS_OHNE_PREIS = "ohne Preis"    # Position ohne Einheitspreis oder gar keine Position
STATUS_KEIN_ELEMENT = "kein Element"

EINHEITEN = {"Stück": "Stk", "Länge": "m", "Fläche": "m²", "Volumen": "m³"}


def setze_status(bauteile, vorlage):
    """Ordnet jedes Bauteil seiner Position in der ausgefuellten Vorlage zu und setzt den Status.

    Neue Spalten: position, bezeichnung, mengenart, mengenspalte, einheit, einheitspreis, status
    (dazu vorlage_zeile und zuordnung_art aus ordne_positionen).
    """
    bauteile = ordne_positionen(bauteile, vorlage)
    werte = {spalte: [] for spalte in ["position", "bezeichnung", "mengenart", "mengenspalte",
                                       "einheit", "einheitspreis", "status"]}

    for _, bauteil in bauteile.iterrows():
        if not isinstance(bauteil["ebkp_element"], str):
            position, status = None, STATUS_KEIN_ELEMENT
        elif bauteil["zuordnung_art"] is None:
            position, status = None, STATUS_OHNE_PREIS
        else:
            position = vorlage.loc[bauteil["vorlage_zeile"]]
            preis = position["einheitspreis"]
            if pd.isna(preis) or preis <= 0:
                status = STATUS_OHNE_PREIS
            elif bauteil["zuordnung_art"] == "exakt":
                status = STATUS_TYP
            else:
                status = STATUS_GESCHAETZT

        werte["status"].append(status)
        if position is None:
            for spalte in ["position", "bezeichnung", "mengenart", "mengenspalte", "einheit", "einheitspreis"]:
                werte[spalte].append(None)
            continue
        preis = position["einheitspreis"]
        werte["position"].append(position["position"])
        werte["bezeichnung"].append(position["bezeichnung"])
        werte["mengenart"].append(position["mengenart"])
        werte["mengenspalte"].append(MENGENSPALTEN.get(position["mengenart"]))
        werte["einheit"].append(EINHEITEN.get(position["mengenart"]))
        werte["einheitspreis"].append(preis if pd.notna(preis) and preis > 0 else None)

    for spalte, liste in werte.items():
        bauteile[spalte] = liste
    return bauteile


if __name__ == "__main__":
    # Test im Terminal: python -m mapping.position
    from importers.ifc_reader import lese_alle_ifc
    from importers.zuordnung_reader import lese_zuordnung
    from mapping.element import ordne_elemente

    pd.set_option("display.width", 200)
    zuordnung = lese_zuordnung()
    bauteile = lese_alle_ifc("daten", zuordnung["einstellungen"])
    bauteile, _ = ordne_elemente(bauteile, zuordnung["elemente"])
    bauteile = bestimme_typ_merkmal(bauteile, zuordnung["typ_schluessel"])

    rand = zuordnung["typ_schluessel"].iloc[0]["ebkp_element"]     # Element der Randstein-Regel
    randsteine = bauteile[(bauteile["ebkp_element"] == rand) & (bauteile["klasse"] == "IfcKerb")]
    anzahl = randsteine["typ_merkmal"].value_counts().sort_index()
    print(rand, "/ IfcKerb: Typ-Merkmale", len(anzahl), "(Soll: 13, von «4.21» bis «4.86 Übergang»)")
    print(anzahl.to_string())

    # Gleiche Typen mit unterschiedlicher Schreibweise muessen dasselbe Merkmal ergeben
    for text in ["Typ 4.22 (TBA ZG)", "Typ 4.22(TBA ZG)", "Typ 4.84 (TBA ZG) - Übergangsstein 14/10"]:
        probe = pd.DataFrame([{"ebkp_element": rand, "klasse": "IfcKerb", "typ_schicht": text}])
        print(f"  «{text}» -> «{bestimme_typ_merkmal(probe, zuordnung['typ_schluessel'])['typ_merkmal'][0]}»")

    print("\nKombinationen (Element, Klasse, Typ-Merkmal):",
          bauteile.groupby(["ebkp_element", "klasse", "typ_merkmal"]).ngroups, "(Soll: 146 Positionen)")
    print("Bauteile ohne Typ-Merkmal:", (bauteile["typ_merkmal"] == "").sum())
