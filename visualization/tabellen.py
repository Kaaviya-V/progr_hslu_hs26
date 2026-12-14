"""Tabellen fuer die Anzeige aufbereiten (Formatierung, Spaltennamen, Status-Symbole).

Hier steht nur Darstellung, keine Fachlogik: Die Werte kommen fertig berechnet aus
calculation/ und validation/; diese Funktionen machen sie lesbar fuer die Oberflaeche.
"""

import pandas as pd
import streamlit as st

from validation.model_checks import FEHLER

OK, WARNUNG, FEHLT, OFFEN = "✓", "⚠", "✗", "○"


# ------------------------------------------------------------------ Zahlen als Text

def zahl(wert, stellen=0):
    """Zahl mit Apostroph als Tausendertrenner: 1234567.8 -> 1'234'568 (stellen=0)."""
    if pd.isna(wert):
        return ""
    return f"{wert:,.{stellen}f}".replace(",", "'")


def menge_mit_einheit(menge, einheit, mengenart):
    """Stueck ohne Nachkommastellen, sonst 1 Stelle, mit Einheit: «1'186.9 m²», «22 Stk»."""
    if pd.isna(menge):
        return ""
    stellen = 0 if str(mengenart).lower() == "stück" else 1
    return f"{zahl(menge, stellen)} {einheit if pd.notna(einheit) else ''}".strip()


# ------------------------------------------------------------------ Status

def status(meldungen):
    """Status-Symbol einer Pruefung: ✓ keine Meldung, ⚠ nur Hinweise, ✗ mindestens ein Fehler."""
    if meldungen is None:
        return OFFEN
    if (meldungen["schwere"] == FEHLER).any():
        return FEHLT
    if len(meldungen):
        return WARNUNG
    return OK


def anzahl_text(meldungen):
    """Kurzer Text wie «2 Fehler · 5 Hinweise» oder «keine Meldungen»."""
    if meldungen is None:
        return "noch nicht ausgeführt"
    fehler = int((meldungen["schwere"] == FEHLER).sum())
    hinweise = len(meldungen) - fehler
    hinweis_wort = "Hinweis" if hinweise == 1 else "Hinweise"
    teile = ([f"{fehler} Fehler"] if fehler else []) + ([f"{hinweise} {hinweis_wort}"] if hinweise else [])
    return " · ".join(teile) or "keine Meldungen"


# ------------------------------------------------------------------ Tabellen

def meldungen_tabelle_v2(meldungen):
    """Alle Meldungen mit Position und Excel-Zeile der Vorlage (falls vorhanden)."""
    leer = pd.Series([None] * len(meldungen), index=meldungen.index)
    zeile = meldungen.get("excel_zeile", leer)
    return pd.DataFrame({
        "Prüfung": [f"{FEHLT if s == FEHLER else WARNUNG} {p}"
                    for s, p in zip(meldungen["schwere"], meldungen["pruefung"])],
        "Fachmodell": meldungen.get("fachmodell", leer),
        "Position": meldungen.get("position", leer),
        "Excel-Zeile": ["" if pd.isna(z) else str(int(z)) for z in zeile],
        "GUID": meldungen.get("guid", leer),
        "Meldung": meldungen["meldung"],
    }).fillna("")


def mengenauszug_tabelle(auszug):
    """Mengenauszug je eBKP-T-Element (Zwischenergebnis Schritt 3, ohne Preise)."""
    return pd.DataFrame({
        "Element": auszug["ebkp_element"],
        "Bezeichnung": auszug["ebkp_bezeichnung"],
        "Bauteile": auszug["bauteile"],
        "Stück": auszug["anzahl"].map(zahl),
        "Länge (m)": auszug["laenge"].map(lambda w: zahl(w, 1)),
        "Fläche (m²)": auszug["flaeche"].map(lambda w: zahl(w, 1)),
        "Volumen (m³)": auszug["volumen"].map(lambda w: zahl(w, 1)),
    })


def positionen_tabelle(positionen, element=None, suche=""):
    """Kosten je Position der Vorlage: gefiltert, nach Kosten sortiert, formatiert."""
    tabelle = positionen
    if element:
        tabelle = tabelle[tabelle["ebkp_element"] == element]
    if suche:
        texte = tabelle["position"] + " " + tabelle["bezeichnung"] + " " + tabelle["typ_merkmal"]
        tabelle = tabelle[texte.str.contains(suche, case=False, regex=False)]
    tabelle = tabelle.sort_values("kosten", ascending=False, na_position="last")
    return pd.DataFrame({
        "Position": tabelle["position"],
        "Element": tabelle["ebkp_bezeichnung"],
        "Bezeichnung": tabelle["bezeichnung"],
        "Bauteile": tabelle["anzahl_bauteile"],
        "Menge": [menge_mit_einheit(m, e, a) for m, e, a
                  in zip(tabelle["menge"], tabelle["einheit"], tabelle["mengenart"])],
        "EP CHF": tabelle["einheitspreis"].map(lambda w: zahl(w, 2)),
        "Kosten CHF": tabelle["kosten"].map(lambda w: zahl(w, 2)),
        "Anteil": pd.to_numeric(tabelle["anteil"]),
        "Hinweis": tabelle["hinweis"].fillna(""),
    })


# Anteil als Balken; die uebrigen Spalten brauchen kein besonderes Format
POSITIONEN_SPALTEN = {
    "Anteil": st.column_config.ProgressColumn("Anteil", format="percent", min_value=0, max_value=1, width="small"),
}


def bauteile_tabelle_v2(bauteile, status_filter=None):
    """Bauteilliste V2. Spalten, die es im aktuellen Schritt noch nicht gibt, bleiben leer."""
    if status_filter:
        bauteile = bauteile[bauteile["status"] == status_filter]
    leer = pd.Series([""] * len(bauteile), index=bauteile.index)
    if "menge" in bauteile.columns:
        menge = [menge_mit_einheit(m, e, a) if pd.notna(a) else ""
                 for m, e, a in zip(bauteile["menge"], bauteile["einheit"], bauteile["mengenart"])]
        kosten = bauteile["kosten"].map(lambda w: zahl(w, 2))
    else:
        menge = kosten = leer
    return pd.DataFrame({
        "Status": bauteile.get("status", leer),
        "Fachmodell": bauteile["fachmodell"],
        "GUID": bauteile["guid"],
        "IFC-Klasse": bauteile["klasse"],
        "IFC-Typ": bauteile.get("ifc_typ", leer),
        "IFC-Typobjekt": bauteile.get("ifc_typobjekt", leer),
        "Name": bauteile["name"],
        "Element": bauteile.get("ebkp_element", leer),
        "Element über": bauteile.get("element_ueber", leer),
        "Typ-Merkmal": bauteile.get("typ_merkmal", leer),
        "Position": bauteile.get("position", leer),
        "Menge": menge,
        "Kosten CHF": kosten,
        "Mengenquelle": bauteile["mengenquelle"],
    }).fillna("")
