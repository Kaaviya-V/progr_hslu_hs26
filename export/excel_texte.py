"""Texte sicher nach Excel schreiben (fuer preisvorlage.py und excel_writer.py).

Namen aus dem IFC sind fremde Texte: Beginnt einer mit «=», wuerde Excel ihn als Formel ausfuehren.
Steuerzeichen kann Excel gar nicht speichern, das Schreiben wuerde abbrechen.
"""

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE


def ohne_steuerzeichen(wert):
    """Entfernt in Texten unsichtbare Steuerzeichen; andere Werte bleiben unveraendert."""
    return ILLEGAL_CHARACTERS_RE.sub("", wert) if isinstance(wert, str) else wert


def als_text(zelle):
    """Macht aus einer versehentlichen Formel (Text beginnt mit «=») normalen Text."""
    if zelle.data_type == "f":
        zelle.data_type = "s"
