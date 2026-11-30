"""Schritt 4a: Preisvorlage aus dem Modell erzeugen und wieder einlesen.

Eingabe ist die Bauteiltabelle nach Stufe 1 (mapping/element.py), eine Zeile je Bauteil:
    GlobalId, Fachmodell, Klasse, Name, Stufe_6, Stufe_7, Element, Element_Bez,
    Stueck, Laenge, Flaeche, Volumen
Ausgabe ist eine Excel-Datei mit einer Zeile je Element + Typ, die Mengen sind
schon ausgefüllt, der Nutzer trägt nur noch die Einheitspreise ein.
"""
import io
import re

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

MENGENARTEN = {"Stück": "Stueck", "Länge": "Laenge", "Fläche": "Flaeche", "Volumen": "Volumen"}
EINHEIT = {"Stück": "Stk", "Länge": "m", "Fläche": "m²", "Volumen": "m³"}


def _text(v):
    """Leerzeichen bereinigen, None -> ''."""
    return re.sub(r"\s+", " ", str(v)).strip() if pd.notna(v) and v is not None else ""


def typ_schluessel(bauteil, regeln):
    """Stufe 2: Typ-Merkmal eines Bauteils nach Blatt «Typ-Schlüssel» bestimmen.

    regeln: Liste von dicts mit Element, Klasse, Felder (Liste), Modus, Muster.
    Die erste Regel, deren Element und Klasse passen, gilt; «*» passt immer.
    """
    for r in regeln:
        if r["Element"] not in ("*", bauteil["Element"]):
            continue
        if r["Klasse"] not in ("*", bauteil["Klasse"]):
            continue
        text = next((_text(bauteil.get(f)) for f in r["Felder"] if _text(bauteil.get(f))), "")
        if r["Modus"] == "Muster":
            m = re.search(r["Muster"], text, flags=re.IGNORECASE)
            if m:
                return " ".join(g for g in m.groups() if g)
            return ""  # kein Treffer -> Rückfallposition des Elements
        return text  # Modus «enthält»: ganzer Text ist das Merkmal
    return ""


def standard_mengenart(element, klasse, standards, gruppe):
    """Mengenart vorschlagen: Element+Klasse, dann Element, dann Klasse, sonst erste Menge > 0.

    Nur ein Vorschlag: Der Nutzer prüft die Mengenart in der Vorlage (Auswahlliste).
    """
    art = (standards.get((element, klasse)) or standards.get((element, "*"))
           or standards.get(("*", klasse)))
    if art and gruppe[MENGENARTEN[art]] > 0:
        return art, ""
    for art_alt in ("Länge", "Fläche", "Volumen", "Stück"):
        if gruppe[MENGENARTEN[art_alt]] > 0:
            hinweis = f"Standard {art} hat Menge 0" if art else ""
            return art_alt, hinweis
    return "Stück", "keine Menge im Modell"


def positionen_vorschlagen(bauteile, regeln, standards):
    """Bauteile je Element + Typ-Merkmal gruppieren und Positionsnummern vergeben."""
    df = bauteile[bauteile["Element"].fillna("") != ""].copy()
    df["Typ-Merkmal"] = df.apply(lambda b: typ_schluessel(b, regeln), axis=1)
    mengen = ["Stueck", "Laenge", "Flaeche", "Volumen"]
    grp = (df.groupby(["Element", "Element_Bez", "Klasse", "Typ-Merkmal"], dropna=False)
             .agg(Bauteile=("GlobalId", "count"),
                  Fachmodelle=("Fachmodell", lambda s: ", ".join(sorted(set(s)))),
                  **{m: (m, "sum") for m in mengen})
             .reset_index())
    zeilen = []
    for element, teil in grp.groupby("Element", sort=True):
        teil = teil.sort_values(["Klasse", "Typ-Merkmal"])
        for i, (_, g) in enumerate(teil.iterrows(), start=101):
            art, hinweis = standard_mengenart(element, g["Klasse"], standards, g)
            zeilen.append({
                "Position": f"{element}.{i}", "Element": element,
                "Element-Bezeichnung": g["Element_Bez"], "IFC-Klasse": g["Klasse"],
                "Typ-Merkmal": g["Typ-Merkmal"], "Bezeichnung": g["Typ-Merkmal"] or g["Element_Bez"],
                "Bauteile": g["Bauteile"], "Fachmodelle": g["Fachmodelle"],
                "Stück": g["Stueck"], "Länge (m)": round(g["Laenge"], 2),
                "Fläche (m²)": round(g["Flaeche"], 2), "Volumen (m³)": round(g["Volumen"], 3),
                "Mengenart": art, "Hinweis": hinweis,
            })
    return pd.DataFrame(zeilen)


def erstelle_preisvorlage(bauteile, regeln, standards, projekt=""):
    """Excel-Preisvorlage als Bytes (für st.download_button)."""
    pos = positionen_vorschlagen(bauteile, regeln, standards)
    ohne = bauteile[bauteile["Element"].fillna("") == ""]

    wb = Workbook()
    ws = wb.active
    ws.title = "Positionen"
    kopf = ["Position", "Element", "Element-Bezeichnung", "IFC-Klasse", "Typ-Merkmal",
            "Bezeichnung", "Bauteile", "Fachmodelle", "Stück", "Länge (m)", "Fläche (m²)",
            "Volumen (m³)", "Mengenart", "Menge", "Einheit", "Einheitspreis (CHF)",
            "Kosten (CHF)", "Hinweis"]
    ws.append([f"Preisvorlage {projekt}".strip()])
    ws.append(["Gelbe Felder ausfüllen: Einheitspreis, bei Bedarf Mengenart und Bezeichnung. "
               "Position und Typ-Merkmal nicht ändern, sie verbinden die Zeile mit den Bauteilen."])
    ws.append([])
    ws.append(kopf)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0F5257")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws["A1"].font = Font(bold=True, size=14, color="0F5257")

    gelb = PatternFill("solid", fgColor="FFF2CC")
    for i, p in enumerate(pos.itertuples(index=False), start=5):
        ws.append([p.Position, p.Element, p[2], p[3], p[4], p.Bezeichnung, p.Bauteile,
                   p.Fachmodelle, p[8], p[9], p[10], p[11], p.Mengenart,
                   f'=INDEX(I{i}:L{i},MATCH(M{i},{{"Stück","Länge","Fläche","Volumen"}},0))',
                   f'=INDEX({{"Stk","m","m²","m³"}},MATCH(M{i},{{"Stück","Länge","Fläche","Volumen"}},0))',
                   None, f'=IF(P{i}="","",N{i}*P{i})', p.Hinweis])
        for col in ("F", "M", "P"):
            ws[f"{col}{i}"].fill = gelb
    letzte = 4 + len(pos)
    ws.append([])
    ws.append(["Total (exkl. MwSt.)"] + [None] * 15 + [f"=SUM(Q5:Q{letzte})"])
    ws.cell(letzte + 2, 1).font = ws.cell(letzte + 2, 17).font = Font(bold=True)

    dv = DataValidation(type="list", formula1='"Stück,Länge,Fläche,Volumen"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"M5:M{letzte}")
    for col, w in zip("ABCDEFGHIJKLMNOPQR", [13, 9, 22, 22, 30, 30, 9, 14, 8, 10, 10, 11, 11, 10, 7, 12, 13, 24]):
        ws.column_dimensions[col].width = w
    for col in "IJKLN":
        for r in range(5, letzte + 1):
            ws[f"{col}{r}"].number_format = "#,##0.00"
    for col in "PQ":
        for r in range(5, letzte + 3):
            ws[f"{col}{r}"].number_format = "#,##0"
    ws.freeze_panes = "C5"
    ws.auto_filter.ref = f"A4:R{letzte}"

    ws2 = wb.create_sheet("Ohne Element")
    ws2.append(["Bauteile ohne eBKP-T-Element (nicht in der Vorlage). Zuordnung ergänzen."])
    ws2.append([])
    spalten = ["GlobalId", "Fachmodell", "Klasse", "Name", "Stufe_6", "Stufe_7"]
    ws2.append(spalten)
    for r in ohne[spalten].itertuples(index=False):
        ws2.append(list(r))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), pos


def lese_preisvorlage(datei):
    """Ausgefüllte Vorlage einlesen -> Positionen mit Merkmal, Mengenart, Preis."""
    df = pd.read_excel(datei, sheet_name="Positionen", header=3)
    df = df[df["Position"].astype(str).str.contains(r"\.\d+$", na=False)]
    df["Typ-Merkmal"] = df["Typ-Merkmal"].fillna("").map(_text)
    df["IFC-Klasse"] = df["IFC-Klasse"].fillna("")
    df["Einheitspreis (CHF)"] = pd.to_numeric(df["Einheitspreis (CHF)"], errors="coerce")
    fehler = []
    if df["Position"].duplicated().any():
        fehler.append("Doppelte Positionen: " + ", ".join(df.loc[df["Position"].duplicated(), "Position"]))
    falsch = df[~df["Mengenart"].isin(MENGENARTEN)]
    if len(falsch):
        fehler.append("Ungültige Mengenart in: " + ", ".join(falsch["Position"]))
    ohne_preis = df[df["Einheitspreis (CHF)"].isna() | (df["Einheitspreis (CHF)"] <= 0)]
    return df[["Position", "Element", "IFC-Klasse", "Typ-Merkmal", "Bezeichnung",
               "Mengenart", "Einheitspreis (CHF)"]], fehler, list(ohne_preis["Position"])
