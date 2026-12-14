"""Zuordnung lesen (Version 2): Blaetter Elemente, Typ-Schluessel, Mengenart und Einstellungen.

Die Zuordnung wird mit dem Programm mitgeliefert (config/zuordnung.xlsx) und gilt fuer jedes Projekt.
Ein Buero kann auch eine eigene Datei hochladen.
Alle Blaetter haben den Titel in Zeile 1-2, die Spaltenkoepfe in Zeile 4 und die Daten ab Zeile 5.
Die Spalten werden auf einheitliche Namen ohne Umlaute umbenannt.
"""

import re
from pathlib import Path

import pandas as pd

KOPFZEILE = 3          # pandas zaehlt ab 0: Zeile 4 in Excel
ERSTE_DATENZEILE = 5   # Excel-Zeilennummer der ersten Datenzeile

CONFIG_ORDNER = Path(__file__).resolve().parent.parent / "config"
ZUORDNUNG_DATEI = CONFIG_ORDNER / "zuordnung.xlsx"
BEISPIEL_DATEI = CONFIG_ORDNER / "zuordnung_beispiel.xlsx"

BLAETTER = ["Elemente", "Typ-Schlüssel", "Mengenart", "Einstellungen"]

# Excel-Spaltenkopf -> einheitlicher Spaltenname, je Blatt.
# «Element» heisst hier ebkp_element, weil das neutrale Feld «element» etwas anderes ist (Stufe_7).
SPALTEN_ELEMENTE = {
    "Stichwort 1": "stichwort_1",
    "Stichwort 2 (optional)": "stichwort_2",
    "IFC-Klasse (optional)": "ifc_klasse",
    "Element": "ebkp_element",
    "Bezeichnung": "ebkp_bezeichnung",
    "Hinweis": "hinweis",
}

# Freiwillige Spalten im Blatt «Elemente»: Fehlen sie (aeltere Dateien), bleiben sie leer
OPTIONALE_SPALTEN_ELEMENTE = {
    "IFC-Typ (PredefinedType)": "ifc_typ",
    "IFC-Typobjekt": "ifc_typobjekt",
}

SPALTEN_TYP_SCHLUESSEL = {
    "Element": "ebkp_element",
    "IFC-Klasse": "ifc_klasse",
    "Felder": "felder",
    "Modus": "modus",
    "Suchmuster (Regex)": "suchmuster",
    "Beispiel": "beispiel",
}

SPALTEN_MENGENART = {
    "Element": "ebkp_element",
    "IFC-Klasse": "ifc_klasse",
    "Mengenart": "mengenart",
    "Bemerkung": "bemerkung",
}

SPALTEN_EINSTELLUNGEN = ["Feld", "Property-Set", "Property-Name"]

# Mengenart (Text in Excel) -> Mengenspalte in der Bauteiltabelle von ifc_reader
MENGENARTEN = {
    "stück": "anzahl",
    "länge": "laenge",
    "fläche": "flaeche",
    "volumen": "volumen",
}

# Feld im Blatt «Einstellungen» -> (Gruppe, Name in ifc_reader).
# Achtung: Die Zuordnung schreibt «stueck», ifc_reader nennt die Spalte «anzahl».
FELDER_EINSTELLUNGEN = {
    "bereich": ("felder", "bereich"),
    "bauteilgruppe": ("felder", "bauteilgruppe"),
    "typ_schicht": ("felder", "typ_schicht"),
    "element": ("felder", "element"),
    "stueck": ("mengen", "anzahl"),
    "anzahl": ("mengen", "anzahl"),
    "laenge": ("mengen", "laenge"),
    "flaeche": ("mengen", "flaeche"),
    "volumen": ("mengen", "volumen"),
}


# Diese Felder und Mengen muss das Blatt «Einstellungen» vollstaendig enthalten
PFLICHT_EINSTELLUNGEN = {
    "felder": ["bereich", "bauteilgruppe", "typ_schicht", "element"],
    "mengen": ["anzahl", "laenge", "flaeche", "volumen"],
}
# Felder, aus denen das Typ-Merkmal gelesen werden darf
TYP_FELDER = {"bereich", "bauteilgruppe", "typ_schicht", "element", "name"}


def _als_text(wert):
    """Zahlen als Text: In Excel getippte Codes oder Stichwoerter koennen Zahlen sein."""
    return str(wert) if isinstance(wert, (int, float)) else wert


def _gueltiges_muster(muster):
    """True, wenn der Regex lesbar ist und mindestens eine Gruppe in Klammern hat."""
    try:
        return re.compile(muster).groups > 0
    except (re.error, TypeError):
        return False


def _bereinige(wert):
    """Entfernt Leerzeichen am Rand und doppelte Leerzeichen; leere Texte werden zu None."""
    if isinstance(wert, str):
        wert = " ".join(wert.split())
        if wert == "":
            return None
    if isinstance(wert, float) and pd.isna(wert):
        return None
    return wert


def _schluessel(text):
    """Text als Vergleichsschluessel: bereinigt und klein geschrieben."""
    text = _bereinige(text)
    return text.lower() if isinstance(text, str) else None


def _lese_blatt(excel, blatt, spalten, optionale_spalten=None):
    """Liest ein Blatt, prueft und benennt die Spalten um, entfernt leere Zeilen.

    optionale_spalten duerfen fehlen und werden dann leer angelegt.
    excel_zeile merkt sich die Zeilennummer in Excel, damit Meldungen sagen koennen, wo etwas steht.
    """
    tabelle = excel.parse(blatt, header=KOPFZEILE)
    tabelle.columns = [_bereinige(str(spalte)) for spalte in tabelle.columns]
    fehlend = [kopf for kopf in spalten if kopf not in tabelle.columns]
    if fehlend:
        raise ValueError(f"Im Blatt «{blatt}» fehlen die Spalten: {', '.join(fehlend)} "
                         "(Spaltenköpfe müssen in Zeile 4 stehen).")
    if optionale_spalten:
        for kopf in optionale_spalten:
            if kopf not in tabelle.columns:
                tabelle[kopf] = None
        spalten = {**spalten, **optionale_spalten}      # beide Dictionaries zusammenfuegen
    tabelle = tabelle[list(spalten)].rename(columns=spalten)
    tabelle = tabelle.astype(object).map(_bereinige).map(_als_text)
    tabelle["excel_zeile"] = tabelle.index + ERSTE_DATENZEILE
    datenspalten = list(spalten.values())
    return tabelle.dropna(how="all", subset=datenspalten).reset_index(drop=True)


def lese_elemente(excel):
    """Blatt «Elemente»: eine Zeile pro Regel. Zwischentitel (ohne Element) fallen weg."""
    elemente = _lese_blatt(excel, "Elemente", SPALTEN_ELEMENTE, OPTIONALE_SPALTEN_ELEMENTE)
    return elemente.dropna(subset=["ebkp_element"]).reset_index(drop=True)


def lese_typ_schluessel(excel):
    """Blatt «Typ-Schlüssel»: felder wird zur Liste, z.B. "element, typ_schicht" -> ["element", "typ_schicht"]."""
    typ = _lese_blatt(excel, "Typ-Schlüssel", SPALTEN_TYP_SCHLUESSEL)
    typ["felder"] = typ["felder"].map(
        lambda text: [feld.strip() for feld in text.split(",") if feld.strip()] if isinstance(text, str) else [])
    typ["modus"] = typ["modus"].map(_schluessel)       # «muster» oder «enthält»
    return typ


def lese_mengenart(excel):
    """Blatt «Mengenart»: Vorschlag je Element und Klasse.

    Zusaetzlich mengenspalte: welche Menge des Bauteils gemeint ist (anzahl, laenge, flaeche, volumen).
    """
    mengenart = _lese_blatt(excel, "Mengenart", SPALTEN_MENGENART)
    mengenart["mengenspalte"] = mengenart["mengenart"].map(lambda m: MENGENARTEN.get(_schluessel(m)))
    return mengenart


def lese_einstellungen(excel):
    """Blatt «Einstellungen» im selben Format wie EINSTELLUNGEN_STANDARD in ifc_reader:

    {"felder": {"bereich": ("GoBau_Struktur", "Stufe_4"), ...},
     "mengen": {"anzahl": ("GoBau_Menge", "Anzahl (Stk.)"), ...}}
    Zeilen mit unbekanntem Feld werden uebersprungen.
    """
    tabelle = excel.parse("Einstellungen", header=KOPFZEILE)
    tabelle.columns = [_bereinige(str(spalte)) for spalte in tabelle.columns]
    fehlend = [s for s in SPALTEN_EINSTELLUNGEN if s not in tabelle.columns]
    if fehlend:
        raise ValueError(f"Im Blatt «Einstellungen» fehlen die Spalten: {', '.join(fehlend)} "
                         "(Spaltenköpfe müssen in Zeile 4 stehen).")

    einstellungen = {"felder": {}, "mengen": {}}
    for _, zeile in tabelle.iterrows():
        eintrag = FELDER_EINSTELLUNGEN.get(_schluessel(zeile["Feld"]))
        if eintrag is None:
            continue
        gruppe, feld = eintrag
        einstellungen[gruppe][feld] = (_bereinige(zeile["Property-Set"]), _bereinige(zeile["Property-Name"]))
    return einstellungen


def pruefe_zuordnung(elemente, typ_schluessel, mengenart, einstellungen):
    """Prueft den Inhalt (wichtig bei eigenen Zuordnungen). Gibt eine Liste von Fehlertexten zurueck."""
    fehler = []

    def melde(blatt, tabelle, text):
        for zeile in tabelle["excel_zeile"]:
            fehler.append(f"Blatt «{blatt}», Zeile {zeile}: {text}")

    melde("Elemente", elemente[elemente["ebkp_bezeichnung"].isna()], "Bezeichnung fehlt.")
    # Eine Regel braucht mindestens eine dieser Angaben; nur ein IFC-Typ oder Typobjekt genuegt auch
    ifc_spalten = ["ifc_klasse", "ifc_typ", "ifc_typobjekt"]
    melde("Elemente", elemente[elemente[["stichwort_1"] + ifc_spalten].isna().all(axis=1)],
          "weder Stichwort 1 noch IFC-Klasse, IFC-Typ oder IFC-Typobjekt ausgefüllt.")
    # Ein Element mit zwei Bezeichnungen ergaebe zwei Zeilen fuer dasselbe Element
    erste = elemente.groupby("ebkp_element")["ebkp_bezeichnung"].transform("first")
    melde("Elemente", elemente[elemente["ebkp_bezeichnung"].notna() & (elemente["ebkp_bezeichnung"] != erste)],
          "andere Bezeichnung als weiter oben beim gleichen Element.")
    # Rueckfall-Regeln (ohne Stichwort): gleiche IFC-Angaben duerfen nicht zu zwei Elementen fuehren.
    # Leer wird "", weil groupby leere Werte sonst weglaesst; Typ und Typobjekt ohne Gross-/Kleinschreibung.
    rueckfall = elemente[elemente["stichwort_1"].isna() & elemente[ifc_spalten].notna().any(axis=1)]
    gruppen = [rueckfall["ifc_klasse"].fillna("")]
    gruppen += [rueckfall[spalte].map(lambda wert: _schluessel(wert) or "") for spalte in ifc_spalten[1:]]
    erstes = rueckfall.groupby(gruppen)["ebkp_element"].transform("first")
    melde("Elemente", rueckfall[rueckfall["ebkp_element"] != erstes],
          "gleiche IFC-Angaben führen weiter oben schon zu einem anderen Element.")

    melde("Typ-Schlüssel", typ_schluessel[typ_schluessel["felder"].map(lambda felder: not felder)], "Felder fehlen.")
    melde("Typ-Schlüssel", typ_schluessel[typ_schluessel["felder"].map(lambda felder: bool(set(felder) - TYP_FELDER))],
          f"unbekanntes Feld (erlaubt: {', '.join(sorted(TYP_FELDER))}).")
    melde("Typ-Schlüssel", typ_schluessel[~typ_schluessel["modus"].isin(["muster", "enthält"])],
          "Modus muss «Muster» oder «enthält» sein.")
    melde("Typ-Schlüssel", typ_schluessel[(typ_schluessel["modus"] == "muster")
                                          & ~typ_schluessel["suchmuster"].map(_gueltiges_muster)],
          "Suchmuster ist ungültig oder hat keine Gruppe in Klammern.")
    melde("Mengenart", mengenart[mengenart["mengenspalte"].isna()],
          "Mengenart muss Stück, Länge, Fläche oder Volumen sein.")

    for gruppe, namen in PFLICHT_EINSTELLUNGEN.items():
        for name in namen:
            if not all(einstellungen[gruppe].get(name, (None, None))):
                fehler.append(f"Blatt «Einstellungen»: Angaben für «{name}» fehlen oder sind unvollständig.")
    return fehler


def lese_zuordnung(quelle=None):
    """Liest die ganze Zuordnung und gibt ein Dictionary zurueck:

    {"elemente": DataFrame, "typ_schluessel": DataFrame, "mengenart": DataFrame,
     "einstellungen": dict, "datei": Name der gelesenen Datei, "hinweis": Text oder None}

    quelle = None:   config/zuordnung.xlsx; fehlt sie, config/zuordnung_beispiel.xlsx (mit Hinweis).
    quelle = Pfad oder hochgeladene Datei (BytesIO): genau diese Datei.
    Ist die Datei kein Excel oder fehlt ein Blatt/eine Spalte, gibt es einen ValueError mit verstaendlichem Text.
    """
    hinweis = None
    if quelle is None:
        if ZUORDNUNG_DATEI.exists():
            quelle = ZUORDNUNG_DATEI
        elif BEISPIEL_DATEI.exists():
            quelle = BEISPIEL_DATEI
            hinweis = ("config/zuordnung.xlsx fehlt – es gilt die Beispiel-Zuordnung "
                       "mit Platzhalter-Codes (X 1.1, X 1.2 …) statt echter eBKP-T-Elemente.")
        else:
            raise FileNotFoundError("Keine Zuordnung gefunden: weder config/zuordnung.xlsx "
                                    "noch config/zuordnung_beispiel.xlsx ist vorhanden.")

    try:
        excel = pd.ExcelFile(quelle)
    except Exception as fehler:      # z.B. umbenannte Textdatei oder altes .xls
        raise ValueError("Die Zuordnung ist keine lesbare Excel-Datei (.xlsx).") from fehler
    fehlend = [blatt for blatt in BLAETTER if blatt not in excel.sheet_names]
    if fehlend:
        raise ValueError(f"In der Zuordnung fehlen die Blätter: {', '.join(fehlend)}.")

    elemente, typ_schluessel = lese_elemente(excel), lese_typ_schluessel(excel)
    mengenart, einstellungen = lese_mengenart(excel), lese_einstellungen(excel)
    fehler = pruefe_zuordnung(elemente, typ_schluessel, mengenart, einstellungen)
    if fehler:
        mehr = f" (und {len(fehler) - 1} weitere Fehler)" if len(fehler) > 1 else ""
        raise ValueError(f"Zuordnung ungültig. {fehler[0]}{mehr}")

    return {
        "elemente": elemente,
        "typ_schluessel": typ_schluessel,
        "mengenart": mengenart,
        "einstellungen": einstellungen,
        "datei": getattr(quelle, "name", str(quelle)),
        "hinweis": hinweis,
    }


if __name__ == "__main__":
    # Test im Terminal: python -m importers.zuordnung_reader
    from importers.ifc_reader import EINSTELLUNGEN_STANDARD

    pd.set_option("display.width", 200)
    zuordnung = lese_zuordnung()
    print("Datei:", zuordnung["datei"], "| Hinweis:", zuordnung["hinweis"])

    elemente = zuordnung["elemente"]
    print("\nElement-Regeln:", len(elemente), "(Soll: 120)")
    print("  davon nur über Klasse:", elemente["stichwort_1"].isna().sum())
    print("  mit IFC-Typ:", elemente["ifc_typ"].notna().sum(),
          "| mit IFC-Typobjekt:", elemente["ifc_typobjekt"].notna().sum())
    print(elemente.head(3).to_string())

    print("\nTyp-Schlüssel:", len(zuordnung["typ_schluessel"]), "(Soll: 2)")
    print(zuordnung["typ_schluessel"][["ebkp_element", "ifc_klasse", "felder", "modus"]].to_string())

    mengenart = zuordnung["mengenart"]
    print("\nMengenart-Zeilen:", len(mengenart), "(Soll: 37)")
    print("  unbekannte Mengenart:", mengenart["mengenspalte"].isna().sum(), "(Soll: 0)")

    einstellungen = zuordnung["einstellungen"]
    anzahl = len(einstellungen["felder"]) + len(einstellungen["mengen"])
    print("\nEinstellungen:", anzahl, "(Soll: 8)")
    print("Gleich wie EINSTELLUNGEN_STANDARD:", einstellungen == EINSTELLUNGEN_STANDARD, "(Soll: True)")
