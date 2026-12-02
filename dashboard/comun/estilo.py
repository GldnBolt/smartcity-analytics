"""Estilo común de los gráficos y componentes del dashboard.

Paleta categórica sobria, validada para daltonismo entre series adyacentes, en orden fijo (nunca
ciclado): el color sigue a la entidad, no a su posición. Escala secuencial de un solo tono (azul) para magnitudes y
divergente azul-gris-rojo para valores con signo (correlaciones, variaciones).
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

CATEGORICA = ["#1f5f99", "#c0762f", "#1f9583", "#93395f", "#a8932a", "#4f7a24", "#7566b8", "#ad4a37"]
SECUENCIAL = ["#d6e1ec", "#b0c5da", "#87a7c6", "#5f89b1", "#3f6c99", "#2a547d", "#193a5a"]
DIVERGENTE = [[0.0, "#214f7a"], [0.25, "#85a6c4"], [0.5, "#eeeeee"], [0.75, "#cf9282"], [1.0, "#93402f"]]
TEXTO, TEXTO_2, REJILLA = "#1f2933", "#5f6b76", "#e8eaed"
ESTADO = {"ok": "#3d7a4f", "advertencia": "#c9962f", "critico": "#a3433a"}
ALZA, BAJA = DIVERGENTE[-1][1], DIVERGENTE[0][1]   # valores con signo
TENUE, NEUTRO = SECUENCIAL[1], "#b9bfc6"           # serie de fondo y categoría apagada

_CSS = f"""<style>
h1 {{ font-size: 1.65rem !important; font-weight: 600 !important; }}
h2, h3 {{ font-weight: 600 !important; }}
h3 {{ font-size: 1.15rem !important; border-bottom: 1px solid {REJILLA}; padding-bottom: .35rem !important; }}
[data-testid="stMetricValue"] {{ font-size: 1.5rem; font-weight: 600; }}
[data-testid="stMetricLabel"] {{ color: {TEXTO_2}; }}
[data-testid="stDecoration"] {{ display: none; }}
.estado {{ border: 1px solid #d9dde2; border-radius: 4px; padding: .7rem .85rem; min-height: 6.2rem;
           margin-bottom: 1rem; }}
.estado b {{ display: block; }}
.estado small {{ color: {TEXTO_2}; display: block; margin-top: .25rem; font-size: .82rem; }}
.estado i {{ display: inline-block; width: .55rem; height: .55rem; border-radius: 50%; margin-right: .35rem; }}
.estado span {{ font-size: .8rem; color: {TEXTO_2}; }}
</style>"""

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
        texto = f"{valor:,.{0 if isinstance(valor, int) or abs(valor) >= 100 else decimales}f}"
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


def aplicar_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def estado_tecnologia(col, nombre: str, detalle: str, estado: str, etiqueta: str) -> None:
    """Tarjeta de conexión: el estado se lee en el texto; el punto de color solo lo acompaña."""
    from html import escape
    col.markdown(f"<div class='estado'><b>{escape(nombre)}</b>"
                 f"<span><i style='background:{ESTADO[estado]}'></i>{escape(etiqueta)}</span>"
                 f"<small>{escape(detalle)}</small></div>", unsafe_allow_html=True)


def aviso_fuente(error: Exception) -> None:
    st.warning(str(error))


def aviso_excluido(que: str) -> None:
    st.info(f"El filtro de tipo de sensor no incluye {que}.")


def resultado(filas: int, segundos: float, extra: str = "") -> None:
    st.markdown(f"**{filas:,} filas** en {segundos:.2f} s{extra}".replace(",", " "))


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
                  color_discrete_sequence=[NEUTRO, color])
    fig.for_each_trace(lambda t: t.update(name={col: "Diario", "media_movil": "Media móvil 7 días"}[t.name],
                                          hovertemplate="%{y:.1f}"))
    return lineas(fig)
