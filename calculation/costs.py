"""Berechnen (Version 2): Mengen und Kosten je Bauteil, Position, Element und Hauptgruppe.

Die Mengenart der Position bestimmt, welche Menge des Bauteils zaehlt
(z.B. Fläche -> Spalte flaeche). Kosten = Menge x Einheitspreis, Total exkl. MwSt.
Fehlende Preise und Mengen werden nicht still mit 0 gerechnet, sondern als Hinweis ausgewiesen.
Version 1: calculation/Z_costs_v1.py
"""

import pandas as pd

from mapping.position import EINHEITEN, STATUS_GESCHAETZT

POSITION_SPALTEN = [
    "position", "ebkp_element", "ebkp_bezeichnung", "ifc_klasse", "typ_merkmal", "bezeichnung",
    "anzahl_bauteile", "mengenart", "menge", "einheit", "einheitspreis", "kosten", "anteil", "hinweis",
]


def _massgebende_menge(bauteil):
    """Holt beim Bauteil die Menge aus der Spalte, die zur Mengenart der Position passt."""
    spalte = bauteil["mengenspalte"]
    if pd.isna(spalte):
        return None
    return bauteil[spalte]


def _hinweis_v2(position):
    """Text fuer die Spalte hinweis je Position: ohne Bauteil, Menge 0, ohne Preis, geschaetzte Bauteile."""
    hinweise = []
    if position["anzahl_bauteile"] == 0:
        hinweise.append("kein Bauteil im Modell")
    elif position["menge"] == 0:
        hinweise.append(f"Menge in {position['mengenart']} ist 0")
    if pd.isna(position["einheitspreis"]) or position["einheitspreis"] <= 0:
        hinweise.append("ohne Preis")
    if position["anzahl_geschaetzt"] > 0:
        hinweise.append(f"{position['anzahl_geschaetzt']} Bauteile geschätzt (Rückfallposition)")
    return "; ".join(hinweise) or None


def berechne_kosten_v2(bauteile, vorlage):
    """Schritt 5: Kosten aus der Vorlage berechnen.

    bauteile: mit Status aus mapping/position.py setze_status (Spalten mengenspalte, einheitspreis, status ...)
    vorlage:  aus export/preisvorlage.py lese_preisvorlage
    Gibt ein Dictionary zurueck:
      bauteile    - jedes Bauteil mit menge und kosten (rueckfuehrbar ueber die GUID)
      positionen  - eine Zeile je Position der Vorlage (auch ohne Bauteil)
      elemente    - Summe je eBKP-T-Element
      hauptgruppen- Summe je Hauptgruppe (erster Buchstabe des Elements, z.B. «R»)
      total       - Total exkl. MwSt. (ohne Preis zaehlt nicht mit)
    """
    # Je Bauteil: Menge aus der Spalte der Mengenart, Kosten = Menge x Einheitspreis
    bauteile = bauteile.copy()
    bauteile["menge"] = pd.to_numeric(bauteile.apply(_massgebende_menge, axis=1), errors="coerce").fillna(0.0)
    bauteile["kosten"] = bauteile["menge"] * pd.to_numeric(bauteile["einheitspreis"], errors="coerce")

    # Je Position: Summen ueber die zugeordneten Bauteile (exakt und Rueckfall)
    mit_position = bauteile[bauteile["vorlage_zeile"].notna()]
    summen = mit_position.groupby("vorlage_zeile").agg(
        anzahl_bauteile=("guid", "count"),
        anzahl_geschaetzt=("status", lambda s: (s == STATUS_GESCHAETZT).sum()),
        menge=("menge", "sum"),
    )
    positionen = vorlage.join(summen)       # Index der Vorlage = vorlage_zeile
    positionen["anzahl_bauteile"] = positionen["anzahl_bauteile"].fillna(0).astype(int)
    positionen["anzahl_geschaetzt"] = positionen["anzahl_geschaetzt"].fillna(0).astype(int)
    positionen["menge"] = positionen["menge"].fillna(0.0)
    positionen["einheit"] = positionen["mengenart"].map(EINHEITEN)
    preis = positionen["einheitspreis"].where(positionen["einheitspreis"] > 0)   # <= 0 gilt als ohne Preis
    positionen["kosten"] = positionen["menge"] * preis                           # ohne Preis -> leer, nicht 0
    total = positionen["kosten"].sum()
    positionen["anteil"] = positionen["kosten"] / total if total else None
    positionen["hinweis"] = positionen.apply(_hinweis_v2, axis=1)
    positionen = positionen[POSITION_SPALTEN]

    # Je Element und je Hauptgruppe
    elemente = (bauteile[bauteile["ebkp_element"].notna()]
                .groupby(["ebkp_element", "ebkp_bezeichnung"])
                .agg(anzahl_bauteile=("guid", "count"), kosten=("kosten", "sum"))
                .reset_index())
    elemente["hauptgruppe"] = elemente["ebkp_element"].str[0]
    elemente["anteil"] = elemente["kosten"] / total if total else None
    hauptgruppen = (elemente.groupby("hauptgruppe")
                    .agg(anzahl_bauteile=("anzahl_bauteile", "sum"), kosten=("kosten", "sum"))
                    .reset_index())
    hauptgruppen["anteil"] = hauptgruppen["kosten"] / total if total else None

    return {"bauteile": bauteile, "positionen": positionen, "elemente": elemente,
            "hauptgruppen": hauptgruppen, "total": total}
