"""Ablauf ohne Webseite (Version 2), in zwei Teilen.

teil_1: Schritte 1-4  IFC einlesen, Modell pruefen, Elemente zuordnen, Preisvorlage erzeugen
        (dazwischen traegt der Nutzer in Excel die Einheitspreise ein)
teil_2: Schritt 5     ausgefuellte Vorlage einlesen, pruefen, Kosten berechnen
        Schritt 6     Kostenschaetzung als Excel
gesamtmodell:         Schritt 6, optional: IFC-Gesamtmodell (dauert einige Sekunden)

Beide Teile halten an, sobald eine Pruefung einen Fehler meldet (Hinweise erlauben das Weiterfahren).

Im Terminal:
  python pipeline.py                          Vorlage nach daten/ausgabe/ schreiben (ueberschreibt nie)
  python pipeline.py <ausgefuellt.xlsx>       Kosten mit dieser Vorlage berechnen
  python pipeline.py <ausgefuellt.xlsx> <gesamt.ifc>   dazu das Gesamtmodell speichern (ueberschreibt nie)
"""

import sys
from pathlib import Path

import ifcopenshell
import pandas as pd

from calculation.costs import berechne_kosten_v2
from export.excel_writer import schreibe_kostenschaetzung
from export.ifc_writer import oeffne_ifc, schreibe_gesamtmodell
from export.preisvorlage import lese_preisvorlage, schreibe_preisvorlage
from importers.ifc_reader import lese_hochgeladene_ifc, lese_ifc
from importers.zuordnung_reader import lese_zuordnung
from mapping.element import mengenauszug, ordne_elemente
from mapping.preisuebernahme import UEBERNOMMEN, uebernehme_preise
from mapping.position import bestimme_typ_merkmal, positionen_vorschlagen, setze_status
from validation.model_checks import FEHLER, HINWEIS, MELDUNG_SPALTEN, hat_fehler, pruefe_modell
from validation.vorlage_checks import pruefe_spalten, pruefe_vorlage


def _eine_meldung(schwere, schritt, text):
    """Meldungstabelle mit einer Zeile ohne Bauteil, z.B. wenn eine Datei nicht lesbar ist."""
    zeile = {"schwere": schwere, "pruefung": schritt, "guid": None, "fachmodell": None, "meldung": text}
    return pd.DataFrame([zeile], columns=MELDUNG_SPALTEN)


def _stoppe(ergebnis, schritt, text=None):
    """Merkt sich, wo der Ablauf anhaelt. Mit text wird dafuer eine Fehlermeldung eingetragen."""
    if text is not None:
        bisher = ergebnis["meldungen"].get(schritt)
        neu = _eine_meldung(FEHLER, schritt, text)
        if bisher is not None and len(bisher):
            neu = pd.concat([neu, bisher], ignore_index=True)     # vorhandene Hinweise behalten
        ergebnis["meldungen"][schritt] = neu
    ergebnis["gestoppt_bei"] = schritt
    return ergebnis


def _lese_ifc(ifc_dateien, einstellungen):
    """Liest Pfade (Terminal) oder hochgeladene Dateien (Streamlit, haben getvalue)."""
    if not ifc_dateien:
        raise ValueError("Keine IFC-Datei angegeben.")
    if hasattr(ifc_dateien[0], "getvalue"):
        return lese_hochgeladene_ifc(ifc_dateien, einstellungen)
    tabellen = []
    for pfad in ifc_dateien:
        try:
            tabellen.append(lese_ifc(pfad, einstellungen))
        except (ifcopenshell.Error, OSError, RuntimeError) as fehler:
            raise ValueError(f"«{Path(pfad).name}» ist keine lesbare IFC-Datei ({fehler}).") from fehler
    return pd.concat(tabellen, ignore_index=True)


def teil_1(ifc_dateien, projekt="", zuordnung_datei=None):
    """Schritte 1-4. Gibt ein Dictionary mit allen Zwischenergebnissen zurueck.

    ifc_dateien:     Liste von Pfaden oder hochgeladenen Dateien
    zuordnung_datei: eigene Zuordnung des Bueros; None = mitgelieferte

    ergebnis["gestoppt_bei"] ist None, wenn alles durchlief, sonst der Name des Schritts mit Fehlern.
    ergebnis["meldungen"]    enthaelt je Schritt eine Meldungstabelle.
    Danach vorhanden: zuordnung, bauteile, mengenauszug, positionen, vorlage_excel (Bytes).
    """
    ergebnis = {"gestoppt_bei": None, "meldungen": {}, "projekt": projekt}
    meldungen = ergebnis["meldungen"]

    # Zuordnung zuerst: ihr Blatt «Einstellungen» sagt, wo die Werte im IFC stehen
    try:
        zuordnung = lese_zuordnung(zuordnung_datei)
    except (ValueError, OSError) as fehler:
        return _stoppe(ergebnis, "Zuordnung lesen", str(fehler))
    ergebnis["zuordnung"] = zuordnung
    if zuordnung["hinweis"]:
        meldungen["Zuordnung lesen"] = _eine_meldung(HINWEIS, "Zuordnung lesen", zuordnung["hinweis"])

    # Schritt 1: IFC einlesen
    try:
        bauteile = _lese_ifc(ifc_dateien, zuordnung["einstellungen"])
    except ValueError as fehler:
        return _stoppe(ergebnis, "IFC einlesen", str(fehler))
    if bauteile.empty:
        return _stoppe(ergebnis, "IFC einlesen", "Die IFC-Dateien enthalten keine Bauteile.")
    ergebnis["bauteile"] = bauteile

    # Schritt 2: Modell pruefen
    meldungen["Modellprüfung"] = pruefe_modell(bauteile)
    if hat_fehler(meldungen["Modellprüfung"]):
        return _stoppe(ergebnis, "Modellprüfung")

    # Schritt 3: Elemente zuordnen (Konflikte sind Fehler)
    bauteile, meldungen["Elemente"] = ordne_elemente(bauteile, zuordnung["elemente"])
    ergebnis["bauteile"] = bauteile
    if hat_fehler(meldungen["Elemente"]):
        return _stoppe(ergebnis, "Elemente")
    if bauteile["ebkp_element"].isna().all():
        return _stoppe(ergebnis, "Elemente", "Kein einziges Bauteil hat ein Element. Passt die Zuordnung zum Modell?")
    ergebnis["mengenauszug"] = mengenauszug(bauteile)

    # Schritt 4: Preisvorlage erzeugen
    try:
        bauteile = bestimme_typ_merkmal(bauteile, zuordnung["typ_schluessel"])
    except ValueError as fehler:         # z.B. ungueltiges Suchmuster in einer eigenen Zuordnung
        return _stoppe(ergebnis, "Preisvorlage", str(fehler))
    positionen = positionen_vorschlagen(bauteile, zuordnung["mengenart"])
    ergebnis.update(bauteile=bauteile, positionen=positionen,
                    vorlage_excel=schreibe_preisvorlage(positionen, bauteile, projekt))
    return ergebnis


def vorlage_mit_preisen(ergebnis_1, fruehere_datei):
    """Optional zwischen teil_1 und teil_2: neue Preisvorlage mit Preisen einer frueheren Vorlage.

    Gibt ein Dictionary zurueck: fehler (Text oder None), excel (Bytes), meldungen, uebernommen, offen.
    ergebnis_1 wird nicht veraendert. Bei einem Fehler gibt es kein excel.
    """
    try:
        fruehere = lese_preisvorlage(fruehere_datei)
    except ValueError as fehler:
        return {"fehler": str(fehler)}
    fehlend = pruefe_spalten(fruehere)
    if fehlend:
        return {"fehler": "; ".join(meldung["meldung"] for meldung in fehlend)}
    positionen, meldungen = uebernehme_preise(ergebnis_1["positionen"], fruehere)
    uebernommen = int((positionen["uebernahme"] == UEBERNOMMEN).sum())
    if uebernommen == 0:
        return {"fehler": "Kein einziger Preis konnte übernommen werden. Gehört die frühere Vorlage zu einem "
                          "anderen Projekt oder einer anderen Zuordnung, oder enthält sie keine Preise?"}
    return {"fehler": None, "meldungen": meldungen, "uebernommen": uebernommen,
            "offen": len(positionen) - uebernommen,
            "excel": schreibe_preisvorlage(positionen, ergebnis_1["bauteile"], ergebnis_1["projekt"])}


def teil_2(ergebnis_1, vorlage_datei):
    """Schritte 5-6: ausgefuellte Vorlage einlesen, pruefen, Kosten berechnen, Excel erzeugen.

    ergebnis_1:    Ergebnis von teil_1. Es wird nicht veraendert, so kann man nach einer
                   Korrektur in Excel die Vorlage nochmals hochladen, ohne die IFC neu zu lesen.
    vorlage_datei: Pfad oder hochgeladene Datei

    Das neue Dictionary enthaelt alles aus teil_1, dazu vorlage, kosten (Dictionary aus
    berechne_kosten_v2), total und excel (Bytes). Bei Fehlern in der Vorlage wird NICHT gerechnet.
    """
    if ergebnis_1["gestoppt_bei"]:
        raise ValueError(f"Teil 1 wurde bei «{ergebnis_1['gestoppt_bei']}» gestoppt, Teil 2 ist nicht möglich.")
    ergebnis = dict(ergebnis_1)
    ergebnis["meldungen"] = dict(ergebnis_1["meldungen"])    # eigene Kopie, sonst aendert sich ergebnis_1 mit

    try:
        vorlage = lese_preisvorlage(vorlage_datei)
    except ValueError as fehler:
        return _stoppe(ergebnis, "Vorlage prüfen", str(fehler))
    ergebnis["vorlage"] = vorlage
    if vorlage.empty:
        return _stoppe(ergebnis, "Vorlage prüfen", "Die Preisvorlage enthält keine Positionen.")

    # Diese Sperre ist wichtig: Sonst wuerde z.B. die Mengenart «Meter» still mit 0 CHF gerechnet
    ergebnis["meldungen"]["Vorlage prüfen"] = pruefe_vorlage(vorlage, ergebnis["bauteile"])
    if hat_fehler(ergebnis["meldungen"]["Vorlage prüfen"]):
        return _stoppe(ergebnis, "Vorlage prüfen")

    kosten = berechne_kosten_v2(setze_status(ergebnis["bauteile"], vorlage), vorlage)
    ergebnis.update(kosten=kosten, bauteile=kosten["bauteile"], total=kosten["total"])

    # Schritt 6: Export. Uploads haben .name, Pfade als Text nicht
    vorlage_name = Path(str(getattr(vorlage_datei, "name", vorlage_datei))).name
    ergebnis["excel"] = schreibe_kostenschaetzung(ergebnis, vorlage_name)
    return ergebnis


def gesamtmodell(ergebnis_2, ifc_dateien):
    """Schritt 6, optional: IFC-Gesamtmodell als Bytes. ergebnis_2 kommt aus teil_2."""
    if "kosten" not in ergebnis_2:
        raise ValueError("Das Gesamtmodell braucht berechnete Kosten (Teil 2 ohne Fehler).")
    return schreibe_gesamtmodell(oeffne_ifc(ifc_dateien), ergebnis_2["kosten"]["bauteile"],
                                 beispiel=bool(ergebnis_2["zuordnung"]["hinweis"]))


def zusammenfassung_text(ergebnis):
    """Kurzer Text fuer das Terminal: Meldungen je Schritt, dann Stopp oder Ergebnis."""
    zeilen = []
    for schritt, tabelle in ergebnis["meldungen"].items():
        fehler = (tabelle["schwere"] == FEHLER).sum()
        zeilen.append(f"{schritt:16} {fehler:4} Fehler {len(tabelle) - fehler:4} Hinweise")
    if ergebnis["gestoppt_bei"]:
        zeilen.append(f"GESTOPPT bei «{ergebnis['gestoppt_bei']}». Fehler:")
        tabelle = ergebnis["meldungen"][ergebnis["gestoppt_bei"]]
        zeilen += [f"  - {text}" for text in tabelle.loc[tabelle["schwere"] == FEHLER, "meldung"]]
        return "\n".join(zeilen)
    zeilen.append(f"{len(ergebnis['bauteile'])} Bauteile, {len(ergebnis['positionen'])} Positionen")
    if "total" in ergebnis:
        zeilen.append(f"Status: {ergebnis['bauteile']['status'].value_counts().to_dict()}")
        zeilen.append(f"Total exkl. MwSt.: CHF {ergebnis['total']:,.2f}".replace(",", "'"))
    return "\n".join(zeilen)


if __name__ == "__main__":
    ifc_dateien = sorted(Path("daten").glob("*.ifc"))
    ergebnis = teil_1(ifc_dateien)
    if len(sys.argv) > 1 and not ergebnis["gestoppt_bei"]:
        ergebnis = teil_2(ergebnis, sys.argv[1])
    print(zusammenfassung_text(ergebnis))
    if len(sys.argv) > 2 and "kosten" in ergebnis:
        ziel = Path(sys.argv[2])
        if ziel.exists():
            print(f"Nicht gespeichert: {ziel} gibt es schon.")
        elif ziel.resolve().parent == Path("daten").resolve():
            print("Nicht gespeichert: In daten/ würde es als Fachmodell mitgelesen. Bitte daten/ausgabe/ verwenden.")
        else:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(gesamtmodell(ergebnis, ifc_dateien))
            print("Gespeichert:", ziel)
    if len(sys.argv) == 1 and not ergebnis["gestoppt_bei"]:
        ziel = Path("daten/ausgabe/Preisvorlage.xlsx")
        if ziel.exists():
            print(f"Nicht gespeichert: {ziel} gibt es schon (evtl. mit deinen Preisen). Bitte zuerst umbenennen.")
        else:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(ergebnis["vorlage_excel"])
            print("Gespeichert:", ziel)
