"""Stufe 1: jedem Bauteil ein eBKP-T-Element zuordnen (Stichwoerter, sonst IFC-Klasse).

Die Regeln kommen aus dem Blatt «Elemente» der Zuordnung (importers/zuordnung_reader.py).
Eine Regel trifft, wenn
  - Stichwort 1 in einem der durchsuchten Felder vorkommt (Teilstring, bereinigt, klein),
  - Stichwort 2 (falls ausgefuellt) in irgendeinem durchsuchten Feld vorkommt,
  - die IFC-Klasse (falls ausgefuellt) exakt passt.
Treffen mehrere Regeln, entscheidet die Rangfolge in _rang().
Trifft kein Stichwort, gilt die Regel ohne Stichwort fuer die IFC-Klasse (Rueckfall).
"""

import pandas as pd

from validation.model_checks import FEHLER, HINWEIS, MELDUNG_SPALTEN

# Durchsuchte Felder mit Gewicht: Bauteilbezeichnung zaehlt mehr als die Gruppe
FELD_GEWICHTE = {"element": 2, "name": 2, "typ_schicht": 1, "bauteilgruppe": 1}

PRUEFUNG = "Element"


def _text(wert):
    """Bereinigter Vergleichstext: Leerzeichen am Rand und doppelte weg, alles klein. Leer -> ""."""
    if not isinstance(wert, str):
        return ""
    return " ".join(wert.split()).lower()


def _treffer(bauteil, regel):
    """Prueft eine Stichwort-Regel fuer ein Bauteil.

    Gibt None zurueck, wenn die Regel nicht trifft, sonst ein Dictionary mit
    gewicht, feld, position (Stelle im Text) und bedingungen (Anzahl ausgefuellter Zusatzbedingungen).
    """
    if regel["ifc_klasse"] and regel["ifc_klasse"] != bauteil["klasse"]:
        return None

    texte = {feld: _text(bauteil.get(feld)) for feld in FELD_GEWICHTE}

    stichwort_2 = _text(regel["stichwort_2"])
    if stichwort_2 and not any(stichwort_2 in text for text in texte.values()):
        return None

    # Stichwort 1: in welchem Feld steht es? Bestes Feld = hoechstes Gewicht, dann weiter vorne.
    stichwort_1 = _text(regel["stichwort_1"])
    bester = None
    for feld, text in texte.items():
        position = text.find(stichwort_1)       # -1 = nicht gefunden
        if position < 0:
            continue
        kandidat = {"gewicht": FELD_GEWICHTE[feld], "feld": feld, "position": position}
        if bester is None or (kandidat["gewicht"], -position) > (bester["gewicht"], -bester["position"]):
            bester = kandidat
    if bester is None:
        return None

    bester["bedingungen"] = int(bool(stichwort_2)) + int(bool(regel["ifc_klasse"]))
    return bester


def _rang(treffer, regel):
    """Sortierschluessel: kleiner = besser. Reihenfolge nach CLAUDE.md «Stufe 1»:
    1. hoeheres Gewicht  2. mehr Bedingungen  3. weiter vorne im Text  4. laengeres Stichwort
    """
    return (-treffer["gewicht"], -treffer["bedingungen"], treffer["position"], -len(_text(regel["stichwort_1"])))


def _regel_text(regel):
    """Kurzbeschreibung einer Regel fuer Meldungen, z.B. «Oberboden» (Zeile 40) → X 7.2."""
    teile = f"«{regel['stichwort_1']}»"
    if regel["stichwort_2"]:
        teile += f" + «{regel['stichwort_2']}»"
    if regel["ifc_klasse"]:
        teile += f" [{regel['ifc_klasse']}]"
    return f"{teile} (Zeile {regel['excel_zeile']}) → {regel['ebkp_element']}"


def alle_treffer(bauteil, elemente):
    """Alle Stichwort-Regeln, die fuer ein Bauteil treffen, beste zuerst (zum Nachvollziehen).

    Gibt eine Liste von (rang, regel, treffer) zurueck.
    """
    stichwort_regeln = elemente[elemente["stichwort_1"].notna()]
    liste = []
    for _, regel in stichwort_regeln.iterrows():
        treffer = _treffer(bauteil, regel)
        if treffer is not None:
            liste.append((_rang(treffer, regel), regel, treffer))
    return sorted(liste, key=lambda eintrag: eintrag[0])


def _meldung(schwere, bauteil, text):
    """Baut eine Meldungszeile fuer ein Bauteil."""
    return {"schwere": schwere, "pruefung": PRUEFUNG, "guid": bauteil["guid"],
            "fachmodell": bauteil["fachmodell"], "meldung": text}


def ordne_elemente(bauteile, elemente):
    """Ordnet jedem Bauteil ein eBKP-T-Element zu.

    bauteile: Tabelle aus ifc_reader; elemente: zuordnung["elemente"] aus zuordnung_reader.
    Gibt (bauteile, meldungen) zurueck:
      - bauteile: Kopie mit neuen Spalten ebkp_element, ebkp_bezeichnung, element_ueber
      - meldungen: Tabelle im Format von model_checks (Konflikt = Fehler, nur Klasse / kein Element = Hinweis)
    """
    klassen_regeln = elemente[elemente["stichwort_1"].isna() & elemente["ifc_klasse"].notna()]
    klassen_regeln = klassen_regeln.drop_duplicates(subset="ifc_klasse").set_index("ifc_klasse")

    ergebnis = {"ebkp_element": [], "ebkp_bezeichnung": [], "element_ueber": []}
    meldungen = []

    for _, bauteil in bauteile.iterrows():
        treffer = alle_treffer(bauteil, elemente)
        bezeichnung_bauteil = f"{bauteil['klasse']} «{bauteil['name']}»"

        if treffer:
            bester_rang = treffer[0][0]
            gleichwertig = [regel for rang, regel, _ in treffer if rang == bester_rang]
            verschiedene = {regel["ebkp_element"] for regel in gleichwertig}
            if len(verschiedene) > 1:
                # Konflikt: gleich gute Regeln mit verschiedenem Element -> kein Element, Fehler
                ergebnis["ebkp_element"].append(None)
                ergebnis["ebkp_bezeichnung"].append(None)
                ergebnis["element_ueber"].append("Konflikt")
                regeln = "; ".join(_regel_text(regel) for regel in gleichwertig)
                meldungen.append(_meldung(FEHLER, bauteil,
                                          f"{bezeichnung_bauteil}: Konflikt zwischen gleichwertigen Regeln: {regeln}"))
                continue
            regel, feld = gleichwertig[0], treffer[0][2]["feld"]
            ergebnis["ebkp_element"].append(regel["ebkp_element"])
            ergebnis["ebkp_bezeichnung"].append(regel["ebkp_bezeichnung"])
            ergebnis["element_ueber"].append(f"Stichwort «{regel['stichwort_1']}» in {feld}")

        elif bauteil["klasse"] in klassen_regeln.index:
            regel = klassen_regeln.loc[bauteil["klasse"]]
            ergebnis["ebkp_element"].append(regel["ebkp_element"])
            ergebnis["ebkp_bezeichnung"].append(regel["ebkp_bezeichnung"])
            ergebnis["element_ueber"].append("Klasse")
            meldungen.append(_meldung(HINWEIS, bauteil,
                                      f"{bezeichnung_bauteil}: Element nur über Klasse → {regel['ebkp_element']} "
                                      f"{regel['ebkp_bezeichnung']} (nur grob – prüfen)"))

        else:
            ergebnis["ebkp_element"].append(None)
            ergebnis["ebkp_bezeichnung"].append(None)
            ergebnis["element_ueber"].append("kein Element")
            meldungen.append(_meldung(HINWEIS, bauteil,
                                      f"{bezeichnung_bauteil}: kein Element (kein Stichwort, keine Klassen-Regel)"))

    bauteile = bauteile.copy()
    for spalte, werte in ergebnis.items():
        bauteile[spalte] = werte
    return bauteile, pd.DataFrame(meldungen, columns=MELDUNG_SPALTEN)


def mengenauszug(bauteile):
    """Zwischenergebnis Schritt 3: Anzahl Bauteile und Mengen je eBKP-T-Element (auch ohne Preise)."""
    mit_element = bauteile[bauteile["ebkp_element"].notna()]
    return (mit_element.groupby(["ebkp_element", "ebkp_bezeichnung"])
            .agg(bauteile=("guid", "count"), anzahl=("anzahl", "sum"), laenge=("laenge", "sum"),
                 flaeche=("flaeche", "sum"), volumen=("volumen", "sum"))
            .reset_index())


if __name__ == "__main__":
    # Test im Terminal: python -m mapping.element
    import json
    from pathlib import Path

    from importers.ifc_reader import lese_alle_ifc
    from importers.zuordnung_reader import lese_zuordnung

    pd.set_option("display.width", 200)
    zuordnung = lese_zuordnung()
    bauteile = lese_alle_ifc("daten", zuordnung["einstellungen"])
    bauteile, meldungen = ordne_elemente(bauteile, zuordnung["elemente"])

    print("Bauteile:", len(bauteile), "(Soll: 852)")
    print("mit Element:", bauteile["ebkp_element"].notna().sum(), "(Soll: 852)")
    print("element_ueber:", bauteile["element_ueber"].map(lambda t: t.split(" ")[0]).value_counts().to_dict())
    print("Meldungen:", meldungen["schwere"].value_counts().to_dict(), "(Soll: 0 Fehler)")

    soll = json.loads(Path("daten/test/sollwerte_v2.json").read_text(encoding="utf-8"))["anzahl_je_element"]
    ist = bauteile["ebkp_element"].value_counts()
    print("\nAnzahl Elemente:", len(ist), "(Soll: 32)")
    for element, anzahl in soll.items():
        urteil = "ok" if ist.get(element, 0) == anzahl else "FALSCH"
        print(f"  {element:6} {ist.get(element, 0):4}  Soll {anzahl:4}  {urteil}")

    print("\nMengenauszug je Element:")
    print(mengenauszug(bauteile).round(2).to_string(index=False))
