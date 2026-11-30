"""Diagramm Version 2: Kosten je eBKP-T-Element, gefaerbt nach Hauptgruppe (Plotly).

Waagrechte Balken, geordnet nach Hauptgruppe und darin nach Kosten (groesste oben).
Jede Hauptgruppe hat eine feste Farbe, unabhaengig davon, welche Gruppen im Modell vorkommen.
Der Code steht zusaetzlich vor jedem Namen, die Farbe ist also nie die einzige Information.
Die Farben sind auf dem dunklen Hintergrund auf Unterscheidbarkeit (auch Farbenblindheit) geprueft.

Vorherige Diagramme: visualization/Z_charts_v2_alt.py, visualization/Z_charts_v1.py
"""

import plotly.graph_objects as go

# Feste Farbe je Hauptgruppe; die Reihenfolge der Farben ist geprueft, nicht vertauschen
FARBEN = {"M": "#3987e5", "O": "#d95926", "Q": "#199e70", "R": "#c98500", "S": "#d55181", "T": "#0ca30c"}
FARBE_ANDERE = "#7d8a8f"     # grau: Hauptgruppen, die nicht in der mitgelieferten Zuordnung stehen
TEXT = "#E8EEF0"             # wie textColor im Theme
TEXT_LEISE = "#9AA8AD"
RASTER = "rgba(232, 238, 240, 0.08)"
HOEHE_JE_BALKEN = 26
MAX_ZEICHEN = 42             # laengere Namen werden gekuerzt, der volle Name steht im Tooltip


def chf(betrag):
    """Betrag mit Schweizer Tausendertrennzeichen, ohne Rappen: 123456.7 -> 123'457."""
    return f"{betrag:,.0f}".replace(",", "'")


def _anteil_text(anteil):
    """Anteil in Prozent; sehr kleine Anteile als «<1%» statt «0%»."""
    return "<1%" if 0 < anteil < 0.005 else f"{anteil:.0%}"


def diagramm_kosten_je_element(elemente):
    """Zeichnet das Balkendiagramm und gibt die Plotly-Figur zurueck.

    elemente: Tabelle aus berechne_kosten_v2 (ebkp_element, ebkp_bezeichnung, hauptgruppe, kosten).
    Das Total muss groesser als 0 sein (sonst gibt es keine Anteile).
    """
    daten = elemente.sort_values(["hauptgruppe", "kosten"], ascending=[True, False]).copy()
    total = daten["kosten"].sum()
    daten["anteil"] = daten["kosten"] / total
    daten["voll"] = daten["ebkp_element"] + "  " + daten["ebkp_bezeichnung"]
    daten["name"] = [t if len(t) <= MAX_ZEICHEN else t[:MAX_ZEICHEN - 1] + "…" for t in daten["voll"]]
    daten["text"] = [f"{chf(k)} ({_anteil_text(a)})" if k > 0 else "keine Kosten"
                     for k, a in zip(daten["kosten"], daten["anteil"])]

    fig = go.Figure()
    for gruppe, teil in daten.groupby("hauptgruppe"):       # eine Datenreihe je Hauptgruppe -> Legende
        fig.add_trace(go.Bar(
            x=teil["kosten"], y=teil["ebkp_element"], orientation="h",
            name=f"Hauptgruppe {gruppe}: CHF {chf(teil['kosten'].sum())}",
            marker=dict(color=FARBEN.get(gruppe, FARBE_ANDERE), cornerradius=4),
            text=teil["text"], textposition="outside", textfont=dict(color=TEXT_LEISE, size=12),
            cliponaxis=False,                                # Beschriftung darf ueber den Rand hinaus
            customdata=teil[["voll", "anteil"]].values,
            hovertemplate="<b>%{customdata[0]}</b><br>CHF %{x:,.0f}<br>%{customdata[1]:.1%} vom Total<extra></extra>",
        ))
    fig.update_layout(
        height=HOEHE_JE_BALKEN * len(daten) + 170,
        barmode="overlay", bargap=0.35,                      # overlay: sonst reserviert jede Reihe eigenen Platz
        margin=dict(l=290, r=20, t=110, b=40),               # fester Rand: im verdeckten Tab misst Plotly falsch
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT), separators=".'",
        title=dict(text=f"Kosten je eBKP-T-Element – Total CHF {chf(total)} exkl. MwSt.", x=0, y=1, yref="container",
                   yanchor="top", pad=dict(t=8), font=dict(size=15)),
        showlegend=True,
        legend=dict(orientation="h", x=0, xref="container", y=1, yref="container", yanchor="top",
                    font=dict(color=TEXT), itemclick=False, itemdoubleclick=False),
        hoverlabel=dict(bgcolor="#162024", font_color=TEXT),
    )
    fig.update_layout(legend_y=1 - 38 / fig.layout.height)   # Legende 38 Pixel unter dem oberen Rand
    fig.update_yaxes(type="category", autorange="reversed", automargin=False, showgrid=False, ticks="",
                     ticklabelstandoff=8, categoryorder="array", categoryarray=daten["ebkp_element"],
                     tickvals=daten["ebkp_element"], ticktext=daten["name"])
    fig.update_xaxes(range=[0, daten["kosten"].max() * 1.25], gridcolor=RASTER, zeroline=False,
                     tickfont=dict(color=TEXT_LEISE), tickformat="~s")
    return fig
