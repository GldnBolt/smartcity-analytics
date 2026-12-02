"""Estilo común de los gráficos y componentes del dashboard.

Paleta categórica validada para daltonismo (orden fijo, nunca ciclado): el color sigue a la
entidad, no a su posición. Escala secuencial de un solo tono (azul) para magnitudes y
divergente azul-gris-rojo para valores con signo (correlaciones, variaciones).
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

CATEGORICA = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SECUENCIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DIVERGENTE = [[0.0, "#1757ac"], [0.25, "#6aabf1"], [0.5, "#efefef"], [0.75, "#f0807f"], [1.0, "#b8292a"]]
TEXTO, TEXTO_2, REJILLA = "#191919", "#666666", "#ececec"
ESTADO = {"ok": "#0aac23", "advertencia": "#fbb315", "critico": "#dc3c3d"}

# Colores fijos por entidad: la misma categoría tiene el mismo color en todas las páginas.
COLOR_CATEGORIA = {"Ambiente": CATEGORICA[0], "Movilidad": CATEGORICA[1], "Energía": CATEGORICA[2],
                   "Espacios públicos": CATEGORICA[3]}
COLOR_TIPO = {"calidad_aire": CATEGORICA[0], "trafico": CATEGORICA[1], "energia": CATEGORICA[2],
              "estacionamiento": CATEGORICA[3], "ruido": CATEGORICA[4], "clima": CATEGORICA[5]}

pio.templates["smartcity"] = go.layout.Template(layout=dict(
    font=dict(family="Inter, Segoe UI, sans-serif", size=13, color=TEXTO),
    colorway=CATEGORICA,
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    margin=dict(l=8, r=8, t=84, b=8),
    title=dict(font=dict(size=15, color=TEXTO), x=0, xanchor="left"),
    xaxis=dict(showgrid=False, linecolor="#cfcfcf", ticks="outside", tickcolor="#cfcfcf",
               tickfont=dict(color=TEXTO_2), title=dict(font=dict(color=TEXTO_2))),
    yaxis=dict(gridcolor=REJILLA, zeroline=False, tickfont=dict(color=TEXTO_2),
               title=dict(font=dict(color=TEXTO_2))),
    legend=dict(orientation="h", y=1.01, yanchor="bottom", x=0, xanchor="left", title_text=""),
    hoverlabel=dict(bgcolor="white", bordercolor="#cfcfcf", font=dict(color=TEXTO)),
    bargap=0.25,
))
pio.templates.default = "plotly_white+smartcity"


def lineas(fig: go.Figure) -> go.Figure:
    """Líneas finas de 2 px y tooltip unificado por fecha (crosshair)."""
    fig.update_traces(line=dict(width=2), selector=dict(type="scatter"))
    fig.update_layout(hovermode="x unified")
    return fig


def barras(fig: go.Figure) -> go.Figure:
    fig.update_traces(marker_line_width=0, selector=dict(type="bar"))
    # Barras horizontales: orden por valor total aunque haya varias series de color.
    if any(getattr(t, "orientation", None) == "h" for t in fig.data):
        fig.update_yaxes(categoryorder="total ascending")
    return fig


def mostrar(fig: go.Figure, fuente: str, alto: int = 360) -> None:
    """Dibuja el gráfico e indica de qué tecnología salen los datos."""
    fig.update_layout(height=alto, legend_title_text="")
    if not fig.layout.title.text:          # sin título no hace falta reservar su espacio
        fig.update_layout(margin_t=44 if fig.layout.showlegend is not False else 12)
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
    st.caption(f"Fuente: {fuente}")


def kpi(col, etiqueta: str, valor, unidad: str = "", ayuda: str | None = None, decimales: int = 1):
    if valor is None or valor != valor:  # None o NaN
        texto = "—"
    elif isinstance(valor, (int, float)):
        texto = f"{valor:,.{0 if abs(valor) >= 100 else decimales}f}"
        texto = texto.replace(",", " ")  # separador de miles con espacio
    else:
        texto = str(valor)
    col.metric(etiqueta, f"{texto} {unidad}".strip(), help=ayuda)


def dona(df, nombres: str, valores: str, titulo: str, colores: dict) -> go.Figure:
    """Distribución proporcional, con el total en el centro."""
    import plotly.express as px
    fig = px.pie(df, names=nombres, values=valores, color=nombres, color_discrete_map=colores,
                 hole=0.55, title=titulo)
    fig.update_traces(textinfo="percent", textposition="inside", marker=dict(line=dict(color="white", width=2)),
                      hovertemplate="%{label}<br>%{value:,} (%{percent})<extra></extra>")
    total = f"{int(df[valores].sum()):,}".replace(",", " ")
    # La leyenda va debajo: con seis categorías ocupa dos filas y arriba se montaba sobre el título.
    fig.update_layout(annotations=[dict(text=total, showarrow=False, font=dict(size=18))],
                      uniformtext=dict(minsize=11, mode="hide"),
                      legend=dict(y=-0.04, yanchor="top"), margin=dict(t=48, b=64))
    return fig


def aviso_fuente(error: Exception) -> None:
    st.warning(str(error), icon="⚠️")


def encabezado(titulo: str, descripcion: str) -> None:
    st.title(titulo)
    st.markdown(f"<p style='color:{TEXTO_2};margin-top:-0.6rem'>{descripcion}</p>", unsafe_allow_html=True)


def con_media_movil(df, col: str = "promedio", dias: int = 7):
    """Agrega la media móvil de `dias` días: suaviza el ciclo laborable/fin de semana."""
    df = df.sort_values("fecha").copy()
    df["media_movil"] = df[col].rolling(dias, min_periods=1).mean()
    return df


def serie_con_media(df, col: str, titulo: str, unidad: str, color: str):
    """Serie diaria (tenue) + media móvil de 7 días (color pleno). Un solo eje."""
    import plotly.express as px
    d = con_media_movil(df, col)
    fig = px.line(d, x="fecha", y=[col, "media_movil"], title=titulo,
                  labels={"value": unidad, "fecha": "", "variable": ""},
                  color_discrete_sequence=["#c9c9c9", color])
    fig.for_each_trace(lambda t: t.update(name={col: "Diario", "media_movil": "Media móvil 7 días"}[t.name],
                                          hovertemplate="%{y:.1f}"))
    return lineas(fig)
