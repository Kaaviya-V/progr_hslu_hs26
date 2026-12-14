"""Excel-Export Version 2: Kostenschaetzung und Auffaelligkeiten.

Blaetter:
- Zusammenfassung:     Total exkl. MwSt., Vollstaendigkeit, Summe je Hauptgruppe, Quelldateien
- Kosten je Element:   eine Zeile pro eBKP-T-Element und Totalzeile
- Kosten je Position:  eine Zeile pro Position der Preisvorlage und Totalzeile
- Bauteilliste:        eine Zeile pro Bauteil (GUID, Element, Position, Status, Menge, Kosten)
- Auffaelligkeiten:    alle Pruefmeldungen aus allen Schritten, Fehler zuerst

Die Datei wird entweder gespeichert (ziel = Pfad) oder als Bytes zurueckgegeben
(ziel = None), z.B. fuer den Download-Knopf in Streamlit.
Version 1: export/Z_excel_writer_v1.py
"""

from datetime import datetime
from io import BytesIO

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from export.excel_texte import als_text, ohne_steuerzeichen
from mapping.position import STATUS_GESCHAETZT, STATUS_KEIN_ELEMENT, STATUS_OHNE_PREIS, STATUS_TYP
from validation.model_checks import FEHLER

# Spaltenname im Programm -> Spaltenkopf im Excel; nur diese Spalten werden exportiert
SPALTEN_ELEMENTE = {
    "ebkp_element": "Element",
    "ebkp_bezeichnung": "Bezeichnung",
    "hauptgruppe": "Hauptgruppe",
    "anzahl_bauteile": "Anzahl Bauteile",
    "ohne_preis": "davon ohne Preis",
    "geschaetzt": "davon geschätzt",
    "kosten": "Kosten (CHF)",
    "anteil": "Anteil",
}

SPALTEN_POSITIONEN = {
    "position": "Position",
    "ebkp_element": "Element",
    "ebkp_bezeichnung": "Element-Bezeichnung",
    "ifc_klasse": "IFC-Klasse",
    "typ_merkmal": "Typ-Merkmal",
    "bezeichnung": "Bezeichnung",
    "anzahl_bauteile": "Anzahl Bauteile",
    "mengenart": "Mengenart",
    "menge": "Menge",
    "einheit": "Einheit",
    "einheitspreis": "Einheitspreis (CHF)",
    "kosten": "Kosten (CHF)",
    "anteil": "Anteil",
    "hinweis": "Hinweis",
}

SPALTEN_BAUTEILE = {
    "guid": "GUID",
    "fachmodell": "Fachmodell",
    "datei": "Datei",
    "klasse": "IFC-Klasse",
    "ifc_typ": "IFC-Typ",
    "ifc_typobjekt": "IFC-Typobjekt",
    "name": "Name",
    "bereich": "Bereich",
    "bauteilgruppe": "Bauteilgruppe",
    "typ_schicht": "Typ / Schicht",
    "element": "Bauteilbezeichnung",          # neutrales Feld, nicht das eBKP-T-Element
    "ebkp_element": "eBKP-T-Element",
    "ebkp_bezeichnung": "Element-Bezeichnung",
    "element_ueber": "Element über",
    "typ_merkmal": "Typ-Merkmal",
    "position": "Position",
    "status": "Status",
    "mengenart": "Mengenart",
    "menge": "Menge",
    "einheit": "Einheit",
    "mengenquelle": "Mengenquelle",
    "ersatzfelder": "Aus Ersatzquelle",
    "einheitspreis": "Einheitspreis (CHF)",
    "kosten": "Kosten (CHF)",
}

SPALTEN_MELDUNGEN = {
    "schwere": "Schwere",
    "schritt": "Schritt",
    "pruefung": "Prüfung",
    "guid": "GUID",
    "fachmodell": "Fachmodell",
    "position": "Position",
    "excel_zeile": "Zeile Vorlage",
    "meldung": "Meldung",
}

# Zahlenformate je Excel-Spaltenkopf
FORMATE = {
    "Menge": "#,##0.000",
    "Einheitspreis (CHF)": "#,##0.00",
    "Kosten (CHF)": "#,##0.00",
    "Anteil": "0.0%",
}

KOPF_SCHRIFT = Font(bold=True, color="FFFFFF")
KOPF_FARBE = PatternFill("solid", fgColor="1F4E78")
FEHLER_FARBE = PatternFill("solid", fgColor="F8CBAD")
HINWEIS_FARBE = PatternFill("solid", fgColor="FFF2CC")
MAX_SPALTENBREITE = 60


def _waehle_spalten(tabelle, spalten):
    """Nimmt die gewuenschten Spalten (falls vorhanden) und gibt ihnen die Excel-Namen."""
    vorhanden = [s for s in spalten if s in tabelle.columns]
    return tabelle[vorhanden].rename(columns=spalten).map(ohne_steuerzeichen)


def _gestalte_blatt(blatt):
    """Kopfzeile farbig, Zahlenformate, Spaltenbreiten, Filter und fixierte Kopfzeile."""
    for zelle in blatt[1]:
        zelle.font = KOPF_SCHRIFT
        zelle.fill = KOPF_FARBE

    for spalte in blatt.iter_cols():
        format_ = FORMATE.get(spalte[0].value)
        for zelle in spalte[1:]:
            if format_:
                zelle.number_format = format_
            als_text(zelle)
        # Breite nach dem laengsten Text; Zahlen werden formatiert angezeigt und sind nie so lang
        laengste = max(len(str(z.value)) if isinstance(z.value, str) else 12 for z in spalte if z.value is not None)
        blatt.column_dimensions[get_column_letter(spalte[0].column)].width = min(laengste + 2, MAX_SPALTENBREITE)

    blatt.freeze_panes = "A2"
    blatt.auto_filter.ref = f"A1:{get_column_letter(blatt.max_column)}{blatt.max_row}"


def _faerbe_meldungen(blatt):
    """Faerbt Fehler rot und Hinweise gelb (Spalte A = Schwere)."""
    for zeile in blatt.iter_rows(min_row=2):
        farbe = FEHLER_FARBE if zeile[0].value == FEHLER else HINWEIS_FARBE
        for zelle in zeile:
            zelle.fill = farbe


def sammle_meldungen(meldungen_je_schritt):
    """Haengt die Meldungstabellen aller Schritte untereinander, Fehler zuerst.

    meldungen_je_schritt: {"Modellprüfung": tabelle, "Elemente": tabelle, ...}
    Die Tabellen haben unterschiedliche Spalten (GUID oder Excel-Zeile), fehlende bleiben leer.
    """
    tabellen = [t.assign(schritt=schritt) for schritt, t in meldungen_je_schritt.items() if len(t)]
    if not tabellen:
        return pd.DataFrame(columns=list(SPALTEN_MELDUNGEN))
    alle = pd.concat(tabellen, ignore_index=True)
    alle["ist_fehler"] = alle["schwere"] == FEHLER
    alle = alle.sort_values("ist_fehler", ascending=False, kind="stable").drop(columns="ist_fehler")
    return alle.reset_index(drop=True)


def _mit_total(tabelle, kosten):
    """Haengt die Totalzeile an (Anzahl Bauteile, Kosten, Anteil)."""
    total = {spalte: None for spalte in tabelle.columns}
    total["Bezeichnung"] = "Total exkl. MwSt."
    total["Anzahl Bauteile"] = tabelle["Anzahl Bauteile"].sum()
    total["Kosten (CHF)"] = kosten["total"]
    total["Anteil"] = 1.0 if kosten["total"] else None
    return pd.concat([tabelle, pd.DataFrame([total]).dropna(axis=1)], ignore_index=True)


def _kosten_je_element(kosten):
    """Elemente mit Anzahl Bauteile ohne Preis / geschaetzt. Ganz ohne Preis: Kosten leer statt 0."""
    bauteile = kosten["bauteile"]
    je_element = bauteile.groupby("ebkp_element")["status"]
    elemente = kosten["elemente"].copy()
    elemente["ohne_preis"] = elemente["ebkp_element"].map(je_element.agg(lambda s: (s == STATUS_OHNE_PREIS).sum()))
    elemente["geschaetzt"] = elemente["ebkp_element"].map(je_element.agg(lambda s: (s == STATUS_GESCHAETZT).sum()))
    ganz_ohne = elemente["ohne_preis"] == elemente["anzahl_bauteile"]
    elemente.loc[ganz_ohne, ["kosten", "anteil"]] = None
    return _mit_total(_waehle_spalten(elemente, SPALTEN_ELEMENTE), kosten)


def _zusammenfassung(ergebnis, meldungen, vorlage_name):
    """Kennzahlen als Tabelle mit zwei Spalten (Angabe, Wert)."""
    kosten = ergebnis["kosten"]
    bauteile, positionen = kosten["bauteile"], kosten["positionen"]
    anzahl = bauteile["status"].value_counts()
    ohne_menge = (bauteile["einheitspreis"].notna() & (bauteile["menge"] == 0)).sum()
    unvollstaendig = anzahl.get(STATUS_OHNE_PREIS, 0) + anzahl.get(STATUS_KEIN_ELEMENT, 0) + ohne_menge
    zeilen = [
        ("Kostenschätzung KOSTRA", None),
        ("Erstellt am", datetime.now().strftime("%d.%m.%Y %H:%M")),
        ("Total exkl. MwSt. (CHF)", round(float(kosten["total"]), 2)),
        ("Vollständigkeit", f"unvollständig: {unvollstaendig} Bauteile ohne Preis, Element oder Menge"
         if unvollstaendig else "vollständig"),
        (None, None),
        ("Bauteile im Modell", len(bauteile)),
        ("davon eigene Position mit Preis (Typ)", anzahl.get(STATUS_TYP, 0)),
        ("davon geschätzt (Rückfallposition)", anzahl.get(STATUS_GESCHAETZT, 0)),
        ("davon ohne Preis", anzahl.get(STATUS_OHNE_PREIS, 0)),
        ("davon ohne Element", anzahl.get(STATUS_KEIN_ELEMENT, 0)),
        ("mit Preis, aber Menge 0 (Kosten 0)", ohne_menge),
        ("Positionen in der Vorlage", len(positionen)),
        ("davon ohne Bauteil im Modell", (positionen["anzahl_bauteile"] == 0).sum()),
        ("Fehler", (meldungen["schwere"] == FEHLER).sum()),
        ("Hinweise", (meldungen["schwere"] != FEHLER).sum()),
        (None, None),
    ]
    zeilen += [(f"Hauptgruppe {h.hauptgruppe} (CHF)", round(float(h.kosten), 2))
               for h in kosten["hauptgruppen"].itertuples()]
    zeilen += [(None, None), ("Preisvorlage", vorlage_name), ("Zuordnung", ergebnis["zuordnung"]["datei"])]
    if ergebnis["zuordnung"]["hinweis"]:
        zeilen.append(("Hinweis Zuordnung", ergebnis["zuordnung"]["hinweis"]))
    zeilen += [("Quelldatei", datei) for datei in bauteile["datei"].unique()]
    # dtype=object: Anzahlen bleiben ganze Zahlen, sonst wuerde pandas sie in Kommazahlen umwandeln
    return pd.DataFrame(zeilen, columns=["Angabe", "Wert"], dtype=object)


def schreibe_kostenschaetzung(ergebnis, vorlage_name="", ziel=None):
    """Schreibt die Kostenschaetzung als Excel.

    ergebnis:     Ergebnis von pipeline.teil_2 (braucht kosten, meldungen, zuordnung)
    vorlage_name: Dateiname der ausgefuellten Preisvorlage
    ziel:         Pfad zum Speichern; None -> die Datei wird als Bytes zurueckgegeben
    """
    kosten = ergebnis["kosten"]
    meldungen = sammle_meldungen(ergebnis["meldungen"])
    blaetter = {
        "Zusammenfassung": _zusammenfassung(ergebnis, meldungen, vorlage_name),
        "Kosten je Element": _kosten_je_element(kosten),
        "Kosten je Position": _mit_total(_waehle_spalten(kosten["positionen"], SPALTEN_POSITIONEN), kosten),
        "Bauteilliste": _waehle_spalten(kosten["bauteile"], SPALTEN_BAUTEILE),
        "Auffälligkeiten": _waehle_spalten(meldungen, SPALTEN_MELDUNGEN),
    }

    datei = BytesIO() if ziel is None else ziel
    with pd.ExcelWriter(datei, engine="openpyxl") as writer:
        for name, tabelle in blaetter.items():
            tabelle.to_excel(writer, sheet_name=name, index=False)
            _gestalte_blatt(writer.sheets[name])

        # Totalzeilen fett und nicht im Filterbereich (sonst verschwinden sie oder werden mitsortiert)
        for name in ["Kosten je Element", "Kosten je Position"]:
            blatt = writer.sheets[name]
            blatt.auto_filter.ref = f"A1:{get_column_letter(blatt.max_column)}{blatt.max_row - 1}"
            for zelle in blatt[blatt.max_row]:
                zelle.font = Font(bold=True)

        zusammenfassung = writer.sheets["Zusammenfassung"]
        zusammenfassung.auto_filter.ref = None
        zusammenfassung["A2"].font = Font(bold=True, size=14)
        for angabe, wert in zusammenfassung.iter_rows(min_row=2):
            if "(CHF)" in str(angabe.value):
                wert.number_format = "#,##0.00"
            if angabe.value in ("Total exkl. MwSt. (CHF)", "Vollständigkeit"):
                angabe.font = wert.font = Font(bold=True)
            if str(wert.value).startswith("unvollständig"):
                angabe.fill = wert.fill = HINWEIS_FARBE
        _faerbe_meldungen(writer.sheets["Auffälligkeiten"])

    return datei.getvalue() if ziel is None else None


def schreibe_auffaelligkeiten(meldungen_je_schritt, bauteile=None, ziel=None):
    """Nur die Meldungen als Excel, z.B. fuer den Download nach der Modellpruefung.

    Mit bauteile werden zu jeder Meldung die Angaben des betroffenen Bauteils (per GUID) ergaenzt,
    damit man es im Modell findet und korrigieren kann.
    """
    meldungen = sammle_meldungen(meldungen_je_schritt)
    tabelle = _waehle_spalten(meldungen, SPALTEN_MELDUNGEN)
    if bauteile is not None and meldungen["guid"].notna().any():
        angaben = ["guid", "klasse", "ifc_typ", "ifc_typobjekt", "name", "bereich", "bauteilgruppe",
                   "typ_schicht", "element", "datei"]
        # reindex statt bauteile[angaben]: eine fehlende Spalte wird leer, statt einen Fehler auszuloesen
        details = meldungen[["guid"]].merge(bauteile.reindex(columns=angaben).drop_duplicates("guid"),
                                            on="guid", how="left")
        details = _waehle_spalten(details.drop(columns="guid"), SPALTEN_BAUTEILE)
        tabelle = pd.concat([tabelle, details], axis=1)

    datei = BytesIO() if ziel is None else ziel
    with pd.ExcelWriter(datei, engine="openpyxl") as writer:
        tabelle.to_excel(writer, sheet_name="Auffälligkeiten", index=False)
        _gestalte_blatt(writer.sheets["Auffälligkeiten"])
        _faerbe_meldungen(writer.sheets["Auffälligkeiten"])

    return datei.getvalue() if ziel is None else None
