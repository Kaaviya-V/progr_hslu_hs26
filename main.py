"""KOSTRA – Weboberflaeche Version 2 (Streamlit).

Start im Terminal: streamlit run main.py
Fruehere Staende (eingefroren): Z_main_v1.py, Z_main_v2_alt.py

Streamlit fuehrt dieses Skript bei jedem Klick von oben nach unten neu aus. Teure Ergebnisse
bleiben deshalb im Session State und werden nur bei neuen Uploads neu berechnet.

Aufbau:
1. Seitenleiste: IFC-Upload, optional eigene Zuordnung
2. Teil 1 (Schritte 1-4) rechnen
3. Tab Preisvorlage: Vorlage herunterladen, ausgefuellte hochladen -> Teil 2 (Schritt 5) rechnen
4. Jetzt sind alle Ergebnisse bekannt: Schritte, Kennzahlen und die uebrigen Tabs fuellen

Hier steht keine Fachlogik, nur Ablauf, Anzeige und Aufrufe der Module.
"""

import streamlit as st

from export.excel_writer import sammle_meldungen, schreibe_auffaelligkeiten
from mapping.position import STATUS_GESCHAETZT, STATUS_KEIN_ELEMENT, STATUS_OHNE_PREIS
from pipeline import gesamtmodell, teil_1, teil_2, vorlage_mit_preisen
from validation.model_checks import FEHLER
from visualization.charts import chf, diagramm_kosten_je_element
from visualization.tabellen import (
    FEHLT, OFFEN, OK, POSITIONEN_SPALTEN, anzahl_text, bauteile_tabelle_v2, mengenauszug_tabelle,
    meldungen_tabelle_v2, positionen_tabelle, status,
)

EXCEL_TYP = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Name in der Seitenleiste -> Namen der Schritte in pipeline.py (Schluessel der Meldungen)
SCHRITTE = {
    "IFC einlesen": ["Zuordnung lesen", "IFC einlesen"],
    "Modell prüfen": ["Modellprüfung"],
    "Elemente zuordnen": ["Elemente"],
    "Preisvorlage": ["Preisvorlage"],
    "Vorlage prüfen, berechnen": ["Vorlage prüfen"],
    "Exportieren": [],
}

st.set_page_config(layout="wide", page_title="KOSTRA")
zustand = st.session_state


def kennung(dateien):
    """Eindeutige Nummern der Uploads. Name und Groesse genuegen nicht: Ein geaenderter Preis
    in Excel kann beides gleich lassen, und es wuerde das alte Ergebnis angezeigt."""
    return tuple(datei.file_id for datei in dateien if datei is not None)


# ================================================================== 1 Seitenleiste: Uploads
with st.sidebar:
    st.title("KOSTRA")
    st.caption("vom Modell zur Kostenschätzung")
    ifc_dateien = st.file_uploader("IFC-Modelle", type="ifc", accept_multiple_files=True)
    with st.expander("Eigene Zuordnung (optional)"):
        zuordnung_datei = st.file_uploader("zuordnung.xlsx", type="xlsx",
                                           help="Ohne Upload gilt die mitgelieferte Zuordnung.")
    st.divider()
    schritte_platz = st.container()     # wird unten gefuellt, wenn alle Ergebnisse bekannt sind

if not ifc_dateien:
    with schritte_platz:
        for nummer, name in enumerate(SCHRITTE, start=1):
            st.markdown(f"{OFFEN} &nbsp; **{nummer} {name}**")
    st.info("Links die IFC-Modelle hochladen.")
    st.stop()

# ================================================================== 2 Teil 1: Schritte 1-4
schluessel_1 = (kennung(ifc_dateien), kennung([zuordnung_datei]))
if zustand.get("schluessel_1") != schluessel_1:
    with st.spinner("IFC-Dateien werden gelesen und geprüft …"):
        zustand["ergebnis_1"] = teil_1(ifc_dateien, zuordnung_datei=zuordnung_datei)
    zustand["schluessel_1"] = schluessel_1
ergebnis = zustand["ergebnis_1"]

# Platz reservieren: Inhalt kommt erst nach Teil 2, steht aber auf der Seite weiter oben
meldung_platz = st.container()
kennzahlen_platz = st.container()
tab_pruefung, tab_mengen, tab_vorlage, tab_kosten, tab_bauteile, tab_diagramm, tab_export = st.tabs(
    ["Prüfung", "Mengenauszug", "Preisvorlage", "Kosten je Position", "Bauteile", "Diagramm", "Export"])

# ================================================================== 3 Preisvorlage, Teil 2: Schritt 5
with tab_vorlage:
    if ergebnis["gestoppt_bei"]:
        st.info("Erst verfügbar, wenn die Modelle ohne Fehler geprüft und zugeordnet sind.")
    else:
        links, rechts = st.columns(2)
        with links.container(border=True):
            st.markdown("**1. Preisvorlage herunterladen**")
            st.caption(f"{len(ergebnis['positionen'])} Positionen mit Mengen. In Excel die gelben Felder ausfüllen: "
                       "Einheitspreis, bei Bedarf Mengenart und Bezeichnung.")
            with st.expander("Preise aus einer früheren Vorlage übernehmen (optional)"):
                fruehere_datei = st.file_uploader("Frühere Preisvorlage", type="xlsx")
            vorlage_excel, uebernahme = ergebnis["vorlage_excel"], None
            if fruehere_datei is not None:
                schluessel_p = (schluessel_1, kennung([fruehere_datei]))
                if zustand.get("schluessel_p") != schluessel_p:
                    zustand["uebernahme"] = vorlage_mit_preisen(ergebnis, fruehere_datei)
                    zustand["schluessel_p"] = schluessel_p
                uebernahme = zustand["uebernahme"]
                if uebernahme["fehler"]:
                    st.error(f"{uebernahme['fehler']} Der Download enthält deshalb keine Preise.")
                    uebernahme = None
                else:
                    vorlage_excel = uebernahme["excel"]
                    st.success(f"{uebernahme['uebernommen']} Preise übernommen, {uebernahme['offen']} Positionen offen.")
            st.download_button("Preisvorlage herunterladen", vorlage_excel,
                               file_name="KOSTRA_Preisvorlage.xlsx", mime=EXCEL_TYP, type="primary", width="stretch")
        with rechts.container(border=True):
            st.markdown("**2. Ausgefüllte Vorlage hochladen**")
            vorlage_datei = st.file_uploader("Ausgefüllte Preisvorlage", type="xlsx")

        if uebernahme and len(uebernahme["meldungen"]):
            with st.expander(f"Meldungen zur Preisübernahme ({len(uebernahme['meldungen'])})"):
                st.dataframe(meldungen_tabelle_v2(uebernahme["meldungen"])[["Position", "Excel-Zeile", "Meldung"]],
                             hide_index=True, width="stretch")

        if vorlage_datei is not None:
            schluessel_2 = (schluessel_1, kennung([vorlage_datei]))
            if zustand.get("schluessel_2") != schluessel_2:
                with st.spinner("Vorlage wird geprüft und berechnet …"):
                    zustand["ergebnis_2"] = teil_2(ergebnis, vorlage_datei)
                zustand["schluessel_2"] = schluessel_2
            ergebnis = zustand["ergebnis_2"]
            if not ergebnis["gestoppt_bei"]:
                st.success(f"Vorlage gelesen, Total CHF {chf(ergebnis['total'])} exkl. MwSt.")

# ================================================================== 4 Anzeige
meldungen = ergebnis["meldungen"]
gestoppt = ergebnis["gestoppt_bei"]
bauteile = ergebnis.get("bauteile")
kosten = ergebnis.get("kosten")
alle_meldungen = sammle_meldungen(meldungen)
anzahl_status = bauteile["status"].value_counts() if kosten is not None else {}
ohne_preis = int(anzahl_status.get(STATUS_OHNE_PREIS, 0) + anzahl_status.get(STATUS_KEIN_ELEMENT, 0))
geschaetzt = int(anzahl_status.get(STATUS_GESCHAETZT, 0))
# mit Preis, aber ohne Menge in der gewaehlten Mengenart (z.B. Nagelwand in m²): Kosten 0
ohne_menge = int((bauteile["einheitspreis"].notna() & (bauteile["menge"] == 0)).sum()) if kosten is not None else 0

# --- Seitenleiste: Schritte mit Status
erledigt = {"IFC einlesen": (bauteile is not None, f"{len(bauteile) if bauteile is not None else 0} Bauteile"),
            "Preisvorlage": ("vorlage_excel" in ergebnis, f"{len(ergebnis.get('positionen', []))} Positionen")}
with schritte_platz:
    for nummer, (name, namen) in enumerate(SCHRITTE.items(), start=1):
        tabellen = [meldungen[n] for n in namen if n in meldungen]
        symbol, text = OFFEN, "noch nicht ausgeführt"
        if tabellen:
            symbol, text = status(tabellen[-1]), anzahl_text(tabellen[-1])
        elif erledigt.get(name, (False, ""))[0]:
            symbol, text = OK, erledigt[name][1]
        if gestoppt in namen:
            symbol = FEHLT
        if name == "Exportieren" and "excel" in ergebnis:
            symbol, text = OK, "Excel bereit"
        st.markdown(f"{symbol} &nbsp; **{nummer} {name}**  \n"
                    f"<span style='opacity:0.6;font-size:0.85em'>{text}</span>", unsafe_allow_html=True)

# --- Wichtiges zuoberst: wo gestoppt, unvollstaendiges Total, Beispiel-Zuordnung
with meldung_platz:
    if gestoppt:
        fehlertexte = meldungen[gestoppt].loc[meldungen[gestoppt]["schwere"] == FEHLER, "meldung"]
        mehr = f" (und {len(fehlertexte) - 1} weitere, siehe Tab Prüfung)" if len(fehlertexte) > 1 else ""
        st.error(f"Angehalten bei «{gestoppt}»: {fehlertexte.iloc[0]}{mehr}")
    if ergebnis.get("zuordnung") and ergebnis["zuordnung"]["hinweis"]:
        st.warning(ergebnis["zuordnung"]["hinweis"])
    if ohne_menge:
        st.warning(f"Das Total ist unvollständig: {ohne_menge} Bauteil(e) ohne Menge in der gewählten Mengenart, "
                   "gerechnet mit 0 CHF (siehe Tab Prüfung und Kosten je Position).")
    if ohne_preis:
        st.warning(f"Das Total ist unvollständig: {ohne_preis} Bauteile ohne Preis (siehe Tab Bauteile).")

# --- Kennzahlen
anzahl_fehler = int((alle_meldungen["schwere"] == FEHLER).sum())
with kennzahlen_platz:
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Bauteile", len(bauteile) if bauteile is not None else "–", border=True)
    k2.metric("Positionen", len(ergebnis["positionen"]) if "positionen" in ergebnis else "–", border=True)
    if bauteile is not None and "ebkp_element" in bauteile.columns:
        k3.metric("Mit Element", f"{bauteile['ebkp_element'].notna().mean():.0%}", border=True)
    else:
        k3.metric("Mit Element", "–", border=True)
    k4.metric("Meldungen", f"{anzahl_fehler} / {len(alle_meldungen) - anzahl_fehler}",
              help="Fehler / Hinweise", border=True)
    zusatz = [f"{ohne_preis} ohne Preis"] if ohne_preis else []
    zusatz += [f"{geschaetzt} geschätzt"] if geschaetzt else []
    k5.metric("Total CHF", chf(ergebnis["total"]) if kosten is not None else "–", help="exkl. MwSt.",
              delta=" · ".join(zusatz) or None, delta_color="off", delta_arrow="off", border=True)

NOCH_NICHT = "Erst verfügbar, wenn die ausgefüllte Preisvorlage hochgeladen und ohne Fehler geprüft ist."

with tab_pruefung:
    kacheln = st.columns(3)
    for spalte, titel in zip(kacheln, ["Modellprüfung", "Elemente", "Vorlage prüfen"]):
        with spalte.container(border=True):
            st.markdown(f"**{status(meldungen.get(titel))} {titel}**  \n"
                        f"<span style='opacity:0.6'>{anzahl_text(meldungen.get(titel))}</span>",
                        unsafe_allow_html=True)
    if len(alle_meldungen):
        st.dataframe(meldungen_tabelle_v2(alle_meldungen), hide_index=True, width="stretch",
                     column_config={"Meldung": st.column_config.TextColumn(width="large")})
        st.download_button("Auffälligkeiten als Excel", schreibe_auffaelligkeiten(meldungen, bauteile),
                           file_name="KOSTRA_Auffaelligkeiten.xlsx", mime=EXCEL_TYP)
    else:
        st.caption("Keine Hinweise oder Fehler.")

with tab_mengen:
    if "mengenauszug" in ergebnis:
        st.dataframe(mengenauszug_tabelle(ergebnis["mengenauszug"]), hide_index=True, width="stretch", height=600)
    else:
        st.info("Erst verfügbar, wenn die Elemente ohne Fehler zugeordnet sind.")

with tab_kosten:
    if kosten is None:
        st.info(NOCH_NICHT)
    else:
        filter1, filter2 = st.columns([1, 2])
        element = filter1.selectbox("Element", ["Alle"] + sorted(kosten["positionen"]["ebkp_element"].unique()))
        suche = filter2.text_input("Suche", placeholder="Position, Bezeichnung oder Typ-Merkmal")
        st.dataframe(positionen_tabelle(kosten["positionen"], None if element == "Alle" else element, suche),
                     column_config=POSITIONEN_SPALTEN, hide_index=True, width="stretch", height=600)

with tab_bauteile:
    if bauteile is None:
        st.info("Erst verfügbar, wenn die IFC-Modelle gelesen sind.")
    else:
        auswahl = "Alle"
        if kosten is not None:
            auswahl = st.selectbox("Status", ["Alle"] + list(anzahl_status.index))
        st.dataframe(bauteile_tabelle_v2(bauteile, None if auswahl == "Alle" else auswahl),
                     hide_index=True, width="stretch", height=600)

with tab_diagramm:
    if kosten is None:
        st.info(NOCH_NICHT)
    elif not ergebnis["total"] > 0:
        st.info("Noch keine Kosten: In der Preisvorlage fehlen die Einheitspreise.")
    else:
        st.plotly_chart(diagramm_kosten_je_element(kosten["elemente"]), theme=None, width="stretch")

with tab_export:
    if kosten is None:
        st.info(NOCH_NICHT)
    else:
        excel_kachel, ifc_kachel = st.columns(2)
        with excel_kachel.container(border=True):
            st.markdown("**Kostenschätzung (Excel)**")
            st.caption("Zusammenfassung, Kosten je Element und je Position, Bauteilliste, Auffälligkeiten")
            st.download_button("Excel herunterladen", ergebnis["excel"], file_name="KOSTRA_Kostenschaetzung.xlsx",
                               mime=EXCEL_TYP, type="primary", width="stretch")
        with ifc_kachel.container(border=True):
            st.markdown("**Gesamtmodell (IFC)**")
            st.caption("Alle Fachmodelle in einer Datei, jedes Bauteil mit Pset_KOSTRA und Element")
            # Erst auf Knopfdruck (einige Sekunden, grosse Datei); gilt nur fuer genau diese Uploads
            gespeichert = zustand.get("gesamtmodell")
            if gespeichert is None or gespeichert[0] != zustand["schluessel_2"]:
                if st.button("Gesamtmodell erstellen", width="stretch"):
                    with st.spinner("Gesamtmodell wird erstellt …"):
                        zustand["gesamtmodell"] = (zustand["schluessel_2"], gesamtmodell(ergebnis, ifc_dateien))
                    st.rerun()
            else:
                st.download_button(f"IFC herunterladen ({len(gespeichert[1]) / 1e6:.0f} MB)", gespeichert[1],
                                   file_name="KOSTRA_Gesamtmodell.ifc", mime="application/x-step", width="stretch")
