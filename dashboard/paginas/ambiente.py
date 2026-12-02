"""Ambiente: calidad del aire, clima y ruido."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import (CATEGORICA, ESTADO, SECUENCIAL, TEXTO_2, aviso_excluido, aviso_fuente, barras,
                          encabezado, kpi, mostrar, serie_con_media)
from comun.filtros import TIPOS_AMBIENTE, actuales

VARIABLES = {
    "NO2 (dióxido de nitrógeno)": ("calidad_aire", "no2"),
    "PM10 (partículas)": ("calidad_aire", "pm10"),
    "PM2.5 (partículas finas)": ("calidad_aire", "pm25"),
    "O3 (ozono)": ("calidad_aire", "o3"),
    "Temperatura": ("clima", "temperatura"),
    "Humedad relativa": ("clima", "humedad"),
    "Precipitación": ("clima", "precipitacion"),
    "Ruido LAeq 24 h": ("ruido", "laeq_24h"),
}

f = actuales()
encabezado("Ambiente", f"Calidad del aire, clima y ruido · {f.descripcion}")

try:
    k = datos.mg_kpis(f)
    c = st.columns(4)
    kpi(c[0], "NO2 medio", k["amb_no2_prom"], "µg/m³")
    kpi(c[1], "PM2.5 medio", k["amb_pm25_prom"], "µg/m³")
    kpi(c[2], "Temperatura media", k["amb_temperatura_prom"], "°C")
    kpi(c[3], "Alertas ambientales", k["amb_alertas"])
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)

if not f.seleccion(TIPOS_AMBIENTE):
    aviso_excluido("calidad del aire, clima ni ruido")
    st.stop()

etiqueta = st.selectbox("Variable", [v for v, (t, _) in VARIABLES.items() if f.incluye(t)], index=0)
tipo, variable = VARIABLES[etiqueta]

try:
    meta = datos.pg_unidad_umbral(tipo, variable)
    unidad = meta.get("unidad", "")
    s = datos.pg_serie_diaria(f, tipo, variable)
    if s.empty:
        st.info("Sin datos para esa combinación de filtros.")
    else:
        fig = serie_con_media(s, "promedio", f"{etiqueta}: media diaria de las estaciones", unidad, CATEGORICA[0])
        for nivel, color in (("advertencia", ESTADO["advertencia"]), ("critico", ESTADO["critico"])):
            if meta.get(nivel) is not None and meta[nivel] == meta[nivel]:
                fig.add_hline(y=meta[nivel], line_dash="dot", line_color=color, line_width=1.5,
                              annotation_text=f"Umbral {nivel} ({meta[nivel]:g} {unidad})",
                              annotation_position="top left", annotation_font_color=TEXTO_2)
        mostrar(fig, "PostgreSQL · mediciones_diarias (Spark) y umbrales diarios"
                + (f" · {meta['referencia']}" if meta.get("referencia") else ""))
except cx.ErrorFuente as e:
    aviso_fuente(e)

col1, col2 = st.columns([3, 2])
with col1:
    try:
        m = datos.mg_mapa(f, variable)
        if not m.empty:
            fig = px.scatter_mapbox(m, lat="lat", lon="lon", color="valor", size="valor", size_max=18,
                                 color_continuous_scale=SECUENCIAL, hover_name="sensor_id",
                                 hover_data={"zona": True, "valor": ":.1f", "lat": False, "lon": False},
                                 zoom=10.2, center={"lat": 40.42, "lon": -3.69}, mapbox_style="open-street-map",
                                 title=f"{etiqueta}: valor medio por estación")
            fig.update_layout(margin=dict(l=0, r=0, t=40, b=0), coloraxis_colorbar=dict(title=unidad))
            mostrar(fig, "MongoDB · lecturas (agregación por sensor con coordenadas GeoJSON)", alto=440)
    except Exception as e:  # noqa: BLE001
        aviso_fuente(e)
with col2:
    try:
        d = datos.pg_por_distrito(f, tipo, variable).sort_values("promedio")
        fig = px.bar(d, x="promedio", y="distrito", orientation="h", title="Media por distrito",
                     labels={"promedio": unidad, "distrito": ""}, hover_data={"sensores": True})
        fig.update_traces(marker_color=CATEGORICA[0])
        mostrar(barras(fig), "PostgreSQL · mediciones_diarias + distritos", alto=440)
    except cx.ErrorFuente as e:
        aviso_fuente(e)

st.subheader("Alertas por distrito")
try:
    a = datos.mg_alertas_zona(f, TIPOS_AMBIENTE)
    if a.empty:
        st.info("Sin alertas ambientales en el período.")
    else:
        a = a.sort_values("total", ascending=False)
        largo = a.melt(id_vars="zona", value_vars=["advertencias", "criticas"], var_name="nivel", value_name="alertas")
        largo["nivel"] = largo["nivel"].map({"advertencias": "Advertencia", "criticas": "Crítica"})
        fig = px.bar(largo, x="zona", y="alertas", color="nivel", barmode="stack",
                     color_discrete_map={"Advertencia": ESTADO["advertencia"], "Crítica": ESTADO["critico"]},
                     labels={"zona": "", "alertas": "Alertas", "nivel": ""},
                     category_orders={"zona": a["zona"].tolist()})
        mostrar(barras(fig), "MongoDB · alertas (umbrales leídos de PostgreSQL)")
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
