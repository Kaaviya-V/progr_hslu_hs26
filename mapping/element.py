"""Stufe 1: jedem Bauteil ein eBKP-T-Element zuordnen (Stichwoerter, sonst IFC-Angaben).

Die Regeln kommen aus dem Blatt «Elemente» der Zuordnung (importers/zuordnung_reader.py).
Eine Regel trifft, wenn
  - Stichwort 1 in einem der durchsuchten Felder vorkommt (Teilstring, bereinigt, klein),
  - Stichwort 2 (falls ausgefuellt) in irgendeinem durchsuchten Feld vorkommt,
  - die IFC-Klasse (falls ausgefuellt) exakt passt,
  - der IFC-Typ (falls ausgefuellt) gleich ist, Gross-/Kleinschreibung egal,
  - der Text bei IFC-Typobjekt (falls ausgefuellt) im Namen des Typobjekts vorkommt.
Treffen mehrere Regeln, entscheidet die Rangfolge in _rang().
Trifft kein Stichwort, gilt eine Regel ohne Stichwort (Rueckfall): zuerst Regeln mit IFC-Typ
oder Typobjekt, zuletzt Regeln nur mit IFC-Klasse. Siehe _rang_rueckfall().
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


def _ifc_passt(bauteil, regel):
    """Prueft die IFC-Angaben einer Regel: Klasse, IFC-Typ, Typobjekt. Leer in der Regel = egal."""
    if regel["ifc_klasse"] and regel["ifc_klasse"] != bauteil["klasse"]:
        return False
    # .get statt [..]: Aeltere Tabellen haben die Spalten fuer Typ und Typobjekt nicht
    ifc_typ = _text(regel.get("ifc_typ"))
    if ifc_typ and ifc_typ != _text(bauteil.get("ifc_typ")):
        return False
    # «x in text» ist auch bei leerem x wahr, darum braucht es hier keine eigene Abfrage
    return _text(regel.get("ifc_typobjekt")) in _text(bauteil.get("ifc_typobjekt"))


def _anzahl_typangaben(regel):
    """Wie viele der Angaben IFC-Typ und Typobjekt in der Regel ausgefuellt sind (0, 1 oder 2)."""
    return int(bool(_text(regel.get("ifc_typ")))) + int(bool(_text(regel.get("ifc_typobjekt"))))


def _treffer(bauteil, regel):
    """Prueft eine Stichwort-Regel fuer ein Bauteil.

    Gibt None zurueck, wenn die Regel nicht trifft, sonst ein Dictionary mit
    gewicht, feld, position (Stelle im Text) und bedingungen (Anzahl ausgefuellter Zusatzbedingungen).
    """
    if not _ifc_passt(bauteil, regel):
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

    bester["bedingungen"] = (int(bool(stichwort_2)) + int(bool(regel["ifc_klasse"]))
                             + _anzahl_typangaben(regel))
    return bester


def _rang(treffer, regel):
    """Sortierschluessel: kleiner = besser. Reihenfolge nach CLAUDE.md «Stufe 1»:
    1. hoeheres Gewicht  2. mehr Bedingungen  3. weiter vorne im Text  4. laengeres Stichwort
    """
    return (-treffer["gewicht"], -treffer["bedingungen"], treffer["position"], -len(_text(regel["stichwort_1"])))


def _rang_rueckfall(regel):
    """Sortierschluessel fuer Regeln ohne Stichwort: kleiner = besser.

    1. mehr Angaben zu IFC-Typ/Typobjekt  2. IFC-Klasse ausgefuellt
    """
    return (-_anzahl_typangaben(regel), -int(bool(regel["ifc_klasse"])))


def _rueckfall_text(regel):
    """Worueber eine Regel ohne Stichwort trifft: «Klasse» oder z.B. «IFC-Typ «PAVEMENT»»."""
    teile = []
    if _text(regel.get("ifc_typ")):
        teile.append(f"IFC-Typ «{regel['ifc_typ']}»")
    if _text(regel.get("ifc_typobjekt")):
        teile.append(f"Typobjekt «{regel['ifc_typobjekt']}»")
    return " + ".join(teile) or "Klasse"


def _regel_text(regel):
    """Kurzbeschreibung einer Regel fuer Meldungen, z.B. «Oberboden» (Zeile 40) → X 7.2."""
    teile = []
    if regel["stichwort_1"]:
        teile.append(f"«{regel['stichwort_1']}»")
    if regel["stichwort_2"]:
        teile.append(f"«{regel['stichwort_2']}»")
    if _anzahl_typangaben(regel):
        teile.append(_rueckfall_text(regel))
    text = " + ".join(teile)
    if regel["ifc_klasse"]:
        text += f" [{regel['ifc_klasse']}]"
    return f"{text.strip()} (Zeile {regel['excel_zeile']}) → {regel['ebkp_element']}"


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


def _beste_rueckfall_regeln(bauteil, rueckfall_regeln):
    """Alle gleich guten Regeln ohne Stichwort, die fuer ein Bauteil passen (leere Liste = keine)."""
    passende = [regel for regel in rueckfall_regeln if _ifc_passt(bauteil, regel)]
    if not passende:
        return []
    bester_rang = min(_rang_rueckfall(regel) for regel in passende)
    return [regel for regel in passende if _rang_rueckfall(regel) == bester_rang]


def _meldung(schwere, bauteil, text):
    """Baut eine Meldungszeile fuer ein Bauteil."""
    return {"schwere": schwere, "pruefung": PRUEFUNG, "guid": bauteil["guid"],
            "fachmodell": bauteil["fachmodell"], "meldung": text}


def ordne_elemente(bauteile, elemente):
    """Ordnet jedem Bauteil ein eBKP-T-Element zu.

    bauteile: Tabelle aus ifc_reader; elemente: zuordnung["elemente"] aus zuordnung_reader.
    Gibt (bauteile, meldungen) zurueck:
      - bauteile: Kopie mit neuen Spalten ebkp_element, ebkp_bezeichnung, element_ueber
      - meldungen: Tabelle im Format von model_checks (Konflikt = Fehler, nur IFC-Angaben / kein Element = Hinweis)
    """
    # Regeln ohne Stichwort als Liste von Dictionaries (viel schneller als Tabellenzeilen)
    rueckfall_regeln = elemente[elemente["stichwort_1"].isna()].to_dict("records")

    ergebnis = {"ebkp_element": [], "ebkp_bezeichnung": [], "element_ueber": []}
    meldungen = []

    for _, bauteil in bauteile.iterrows():
        treffer = alle_treffer(bauteil, elemente)
        bezeichnung_bauteil = f"{bauteil['klasse']} «{bauteil['name']}»"

        # Zuerst die Stichwoerter, nur ohne Treffer der Rueckfall ueber die IFC-Angaben
        if treffer:
            bester_rang = treffer[0][0]
            gleichwertig = [regel for rang, regel, _ in treffer if rang == bester_rang]
        else:
            gleichwertig = _beste_rueckfall_regeln(bauteil, rueckfall_regeln)

        if not gleichwertig:
            ergebnis["ebkp_element"].append(None)
            ergebnis["ebkp_bezeichnung"].append(None)
            ergebnis["element_ueber"].append("kein Element")
            meldungen.append(_meldung(HINWEIS, bauteil,
                                      f"{bezeichnung_bauteil}: kein Element (kein Stichwort, keine Regel für die IFC-Angaben)"))
            continue

        if len({regel["ebkp_element"] for regel in gleichwertig}) > 1:
            # Konflikt: gleich gute Regeln mit verschiedenem Element -> kein Element, Fehler
            ergebnis["ebkp_element"].append(None)
            ergebnis["ebkp_bezeichnung"].append(None)
            ergebnis["element_ueber"].append("Konflikt")
            regeln = "; ".join(_regel_text(regel) for regel in gleichwertig)
            meldungen.append(_meldung(FEHLER, bauteil,
                                      f"{bezeichnung_bauteil}: Konflikt zwischen gleichwertigen Regeln: {regeln}"))
            continue

        regel = gleichwertig[0]
        ergebnis["ebkp_element"].append(regel["ebkp_element"])
        ergebnis["ebkp_bezeichnung"].append(regel["ebkp_bezeichnung"])
        if treffer:
            ergebnis["element_ueber"].append(f"Stichwort «{regel['stichwort_1']}» in {treffer[0][2]['feld']}")
        else:
            ueber = _rueckfall_text(regel)
            ergebnis["element_ueber"].append(ueber)
            meldungen.append(_meldung(HINWEIS, bauteil,
                                      f"{bezeichnung_bauteil}: Element nur über {ueber} → {regel['ebkp_element']} "
                                      f"{regel['ebkp_bezeichnung']} (nur grob – prüfen)"))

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
