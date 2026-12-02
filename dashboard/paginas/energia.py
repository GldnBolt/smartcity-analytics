"""Energía: consumo eléctrico por distrito (dato sintético modelado con la temperatura real)."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import CATEGORICA, aviso_excluido, aviso_fuente, barras, encabezado, kpi, mostrar, serie_con_media
from comun.filtros import actuales

f = actuales()
encabezado("Energía", f"Consumo eléctrico por distrito · {f.descripcion}")
st.info("Madrid no publica consumo eléctrico horario: este dato es **sintético**, modelado a partir de "
        "la temperatura real, la hora y el día. Está marcado como tal en las bases de datos.")
if not f.incluye("energia"):
    aviso_excluido("energía")
    st.stop()

try:
    k = datos.mg_kpis(f)
    perfil = datos.mg_consumo_hora(f)
    c = st.columns(4)
    kpi(c[0], "Consumo total", (k["ene_consumo_total_kwh"] or 0) / 1e6, "GWh", decimales=2)
    kpi(c[1], "Pico horario de un distrito", k["ene_pico_kwh"], "kWh")
    if not perfil.empty:
        kpi(c[2], "Consumo medio por hora", perfil["kwh"].mean(), "kWh", "Por distrito")
        kpi(c[3], "Hora de mayor consumo", f"{int(perfil.loc[perfil['kwh'].idxmax(), 'hora']):02d}:00")
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
    perfil = None

col1, col2 = st.columns(2)
with col1:
    if perfil is not None and not perfil.empty:
        fig = px.bar(perfil, x="hora", y="kwh", title="Perfil horario de consumo",
                     labels={"hora": "Hora del día", "kwh": "kWh por distrito"})
        fig.update_traces(marker_color=CATEGORICA[2])
        fig.update_xaxes(dtick=2)
        mostrar(barras(fig), "MongoDB · lecturas de energía ($hour con zona horaria de Madrid)")
with col2:
    try:
        d = datos.pg_por_distrito(f, "energia", "consumo_kwh").sort_values("promedio")
        fig = px.bar(d, x="promedio", y="distrito", orientation="h", title="Consumo medio horario por distrito",
                     labels={"promedio": "kWh", "distrito": ""})
        fig.update_traces(marker_color=CATEGORICA[2])
        mostrar(barras(fig), "PostgreSQL · mediciones_diarias (Spark)")
    except cx.ErrorFuente as e:
        aviso_fuente(e)

try:
    s = datos.pg_serie_diaria(f, "energia", "consumo_kwh")
    s["consumo_mwh"] = s["total_estimado"] / 1000
    fig = serie_con_media(s, "consumo_mwh", "Consumo diario de la ciudad", "MWh", CATEGORICA[2])
    mostrar(fig, "PostgreSQL · mediciones_diarias (promedio × lecturas)", alto=340)
except cx.ErrorFuente as e:
    aviso_fuente(e)

st.subheader("Consumo y temperatura")
try:
    sd = datos.analitica("serie_diaria")
    sd = sd[(sd["fecha"] >= f.desde) & (sd["fecha"] <= f.hasta)]
    ancho = sd.pivot_table(index="fecha", columns="indicador", values="valor").reset_index()
    if {"consumo_energia", "temperatura"} <= set(ancho.columns):
        corr = datos.analitica("correlaciones")
        r = corr[((corr.variable_a == "consumo_energia") & (corr.variable_b == "temperatura"))
                 | ((corr.variable_a == "temperatura") & (corr.variable_b == "consumo_energia"))]
        titulo = "Consumo medio vs. temperatura media diaria"
        if not r.empty:
            titulo += f" (Pearson r = {r.iloc[0]['pearson']:.2f}, calculado con Spark)"
        fig = px.scatter(ancho, x="temperatura", y="consumo_energia", title=titulo, opacity=0.7,
                         labels={"temperatura": "Temperatura (°C)", "consumo_energia": "kWh por distrito y hora"},
                         hover_data={"fecha": True})
        fig.update_traces(marker=dict(color=CATEGORICA[2], size=8, line=dict(width=1, color="white")))
        mostrar(fig, "Spark · analitica.serie_diaria y analitica.correlaciones")
        st.markdown("La relación tiene **forma de U**: el consumo sube con el frío (calefacción) y con el calor "
                    "(climatización). Pearson solo mide relaciones lineales, por eso su r es bajo aunque la "
                    "dependencia sea fuerte.")
except cx.ErrorFuente as e:
    aviso_fuente(e)
