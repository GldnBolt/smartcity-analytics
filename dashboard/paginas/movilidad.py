"""Movilidad: tráfico (sensores IoT e histórico de HDFS vía Spark), autobuses EMT e incidentes."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import (CATEGORICA, TENUE, aviso_excluido, aviso_fuente, barras, encabezado, kpi, lineas,
                          mostrar, serie_con_media)
from comun.filtros import actuales

f = actuales()
encabezado("Movilidad", f"Tráfico, transporte público e incidentes · {f.descripcion}")

try:
    k, kp = datos.mg_kpis(f), datos.pg_kpis(f)
    c = st.columns(4)
    kpi(c[0], "Intensidad media", k["mov_intensidad_prom_veh_h"], "veh/h")
    kpi(c[1], "Velocidad media M-30", k["mov_velocidad_prom_c30"], "km/h")
    kpi(c[2], "Viajeros EMT", kp["viajeros_emt"] / 1e6, "millones", "Suma del período, todas las líneas")
    kpi(c[3], "Incidentes Calle 30", k["mov_accidentes_c30"])
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)

def graficos_trafico():
    col1, col2 = st.columns(2)
    with col1:
        try:
            s = datos.pg_serie_diaria(f, "trafico", "intensidad")
            fig = serie_con_media(s, "promedio", "Intensidad media diaria de tráfico", "veh/h", CATEGORICA[0])
            mostrar(fig, "PostgreSQL · mediciones_diarias (producida por Spark)")
        except cx.ErrorFuente as e:
            aviso_fuente(e)
    with col2:
        try:
            t = datos.analitica("tendencias")
            t = t[(t["indicador"].isin(["hist_intensidad", "trafico_intensidad"]))
                  & t["tipo_periodo"].str.startswith("hora_")]
            t = t[t["indicador"] == "hist_intensidad"] if (t["indicador"] == "hist_intensidad").any() else t
            t["Tipo de día"] = t["tipo_periodo"].map({"hora_laborable": "Laborable",
                                                      "hora_fin_de_semana": "Fin de semana"})
            fig = px.line(t.sort_values("orden"), x="orden", y="valor", color="Tipo de día",
                          color_discrete_sequence=CATEGORICA, markers=True,
                          labels={"orden": "Hora del día", "valor": "veh/h"},
                          title="Perfil horario del tráfico (histórico completo)")
            fig.update_xaxes(dtick=2)
            mostrar(lineas(fig), "Spark · analitica.tendencias (histórico de tráfico en HDFS)")
        except cx.ErrorFuente as e:
            aviso_fuente(e)


if f.incluye("trafico"):
    graficos_trafico()
else:
    aviso_excluido("tráfico: se ocultan sus gráficos (el transporte EMT y los incidentes no son sensores)")

st.subheader("Transporte público EMT")
col1, col2 = st.columns(2)
with col1:
    try:
        d = datos.pg_demanda_hora(f)
        fig = px.line(d, x="hora", y="viajeros", color="tipo_dia", markers=True,
                      color_discrete_sequence=CATEGORICA,
                      labels={"hora": "Hora del día", "viajeros": "Viajeros por hora", "tipo_dia": ""},
                      title="Viajeros por hora (media diaria)")
        fig.update_xaxes(dtick=2)
        mostrar(lineas(fig), "PostgreSQL · demanda_ruta")
    except cx.ErrorFuente as e:
        aviso_fuente(e)
with col2:
    try:
        top = datos.pg_top_lineas(f, 10).sort_values("viajeros")
        top["etiqueta"] = "Línea " + top["linea"].astype(str)
        fig = px.bar(top, x="viajeros", y="etiqueta", orientation="h", hover_name="nombre",
                     labels={"viajeros": "Viajeros", "etiqueta": ""}, title="Las 10 líneas con más viajeros")
        fig.update_traces(marker_color=CATEGORICA[0])
        mostrar(barras(fig), "PostgreSQL · demanda_ruta + rutas (RANK)")
    except cx.ErrorFuente as e:
        aviso_fuente(e)

try:
    dd = datos.pg_demanda_diaria(f)
    fig = px.line(dd, x="fecha", y=["viajeros", "media_7d"], title="Viajeros diarios de la EMT",
                  labels={"value": "Viajeros", "fecha": "", "variable": ""},
                  color_discrete_sequence=[TENUE, CATEGORICA[0]])
    fig.for_each_trace(lambda tr: tr.update(name={"viajeros": "Diario", "media_7d": "Media móvil 7 días"}[tr.name]))
    mostrar(lineas(fig), "PostgreSQL · demanda_ruta (función de ventana para la media móvil)", alto=320)
except cx.ErrorFuente as e:
    aviso_fuente(e)

st.subheader("Incidentes en Calle 30")
try:
    inc = datos.mg_incidentes(f)
    if inc.empty:
        st.info("Sin incidentes en el período.")
    else:
        col1, col2 = st.columns([3, 2])
        fig = px.bar(inc.sort_values("total"), x="total", y="categoria", orientation="h",
                     labels={"total": "Incidentes", "categoria": ""}, title="Incidentes por categoría")
        fig.update_traces(marker_color=CATEGORICA[1])
        with col1:
            mostrar(barras(fig), "MongoDB · incidentes (no hay filtro de distrito: se ubican por vía)")
        col2.dataframe(inc, hide_index=True, use_container_width=True,
                       column_config={"categoria": "Categoría", "total": "Total", "heridos_leves": "Heridos leves",
                                      "heridos_graves": "Heridos graves", "victimas_mortales": "Víctimas mortales",
                                      "en_tunel": "En túnel"})
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
