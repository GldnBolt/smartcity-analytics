"""Resultados de Spark: los 9 análisis de la rúbrica (tablas analitica.* de PostgreSQL)."""
import pandas as pd
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import (ALZA, BAJA, CATEGORICA, COLOR_TIPO, DIVERGENTE, NEUTRO, SECUENCIAL, aviso_fuente, barras,
                          encabezado, lineas, mostrar)
from comun.filtros import actuales

f = actuales()
encabezado("Análisis con Spark",
           "Procesamiento distribuido sobre YARN (3 executors) con DataFrames y Spark SQL. Spark lee de HDFS "
           "(lecturas IoT e histórico de tráfico) y de PostgreSQL, y guarda aquí sus resultados.")


def tabla(nombre):
    try:
        return datos.analitica(nombre)
    except cx.ErrorFuente as e:
        aviso_fuente(e)
        st.stop()


def por_zona(df, col="zona"):
    return df[df[col].isin(f.zonas)] if f.zonas else df


def por_tipo(df, col="tipo"):
    """Filtro de tipo de sensor; el histórico de tráfico usa subtipos (trafico_m30, trafico_urb)."""
    if not f.tipos:
        return df
    return df[df[col].map(lambda t: "trafico" if t.startswith("trafico") else t).isin(f.tipos)]


def en_periodo(df, col="fecha"):
    fechas = pd.to_datetime(df[col]).dt.date
    return df[(fechas >= f.desde) & (fechas <= f.hasta)]


ind = tabla("evolucion_mensual")[["indicador", "etiqueta", "unidad"]].drop_duplicates()
ETIQUETA = dict(zip(ind["indicador"], ind["etiqueta"]))
UNIDAD = dict(zip(ind["indicador"], ind["unidad"]))

pest = st.tabs(["1 · Sensores", "2 · Geografía", "3 · Evolución", "4 · Correlación", "5 · Ranking de zonas",
                "6 · Tendencias", "7 · Anomalías", "8 · Categorías", "9 · Años", "Ejecuciones"])

# 1 ----------------------------------------------------------------------------------------------
with pest[0]:
    st.markdown("**Sensores que generan más información.** `groupBy` + `countDistinct` y `dense_rank` "
                "por fuente; join con los maestros de PostgreSQL por JDBC.")
    act = por_tipo(por_zona(tabla("sensores_actividad")))
    if act.empty:
        st.info("Sin sensores para esos filtros.")
    else:
        fuentes = sorted(act["fuente"].unique(), key=lambda x: not x.startswith("MongoDB"))
        fuente = st.radio("Fuente", fuentes, horizontal=True,
                          help="En el histórico de HDFS muchos puntos de la M-30 empatan: reportan cada 15 min sin huecos")
        top = act[act["fuente"] == fuente].nsmallest(20, "ranking").sort_values("observaciones")
        fig = px.bar(top, x="observaciones", y="sensor_id", orientation="h", color="tipo",
                     color_discrete_map={**COLOR_TIPO, "trafico_m30": CATEGORICA[1], "trafico_urb": CATEGORICA[6]},
                     hover_name="nombre", hover_data={"zona": True, "registros": True, "dias_con_datos": True},
                     labels={"observaciones": "Observaciones", "sensor_id": "", "tipo": ""})
        mostrar(barras(fig), "Spark · analitica.sensores_actividad", alto=520)

# 2 ----------------------------------------------------------------------------------------------
with pest[1]:
    st.markdown("**Distribución geográfica de eventos.** Spark SQL: `UNION ALL` de eventos, alertas y horas de "
                "congestión del histórico de HDFS, unidos a los distritos (centroide de sus barrios).")
    ez = por_zona(tabla("eventos_zona"))
    origen = st.radio("Origen", sorted(ez["origen"].unique()), horizontal=True, key="origen_geo")
    sel = ez[ez["origen"] == origen]
    if origen == "evento" and f.eventos:
        sel = sel[sel["categoria"].isin(f.eventos)]
    if sel.empty:
        st.info("Sin eventos para esos filtros.")
    else:
        por_d = sel.groupby(["zona", "lat", "lon"], as_index=False)["eventos"].sum()
        col1, col2 = st.columns([3, 2])
        with col1:
            fig = px.scatter_mapbox(por_d, lat="lat", lon="lon", size="eventos", color="eventos", size_max=40,
                                    color_continuous_scale=SECUENCIAL, hover_name="zona", zoom=10,
                                    center={"lat": 40.42, "lon": -3.69}, mapbox_style="open-street-map")
            fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
            mostrar(fig, "Spark · analitica.eventos_zona", alto=460)
        with col2:
            cat = sel.groupby("categoria", as_index=False)["eventos"].sum()
            cat = cat.nlargest(10, "eventos").sort_values("eventos")
            fig = px.bar(cat, x="eventos", y="categoria", orientation="h", labels={"eventos": "", "categoria": ""},
                         title="Por categoría")
            fig.update_traces(marker_color=CATEGORICA[0])
            mostrar(barras(fig), "Spark · analitica.eventos_zona", alto=460)

# 3 ----------------------------------------------------------------------------------------------
with pest[2]:
    st.markdown("**Evolución temporal de indicadores urbanos.** Media mensual de la ciudad con `LAG` "
                "(variación respecto al mes anterior) y media móvil de 3 meses (`AVG() OVER`).")
    ev = tabla("evolucion_mensual")
    elegido = st.selectbox("Indicador", sorted(ETIQUETA, key=ETIQUETA.get), format_func=ETIQUETA.get,
                           index=sorted(ETIQUETA, key=ETIQUETA.get).index("no2") if "no2" in ETIQUETA else 0)
    e = en_periodo(ev[ev["indicador"] == elegido], "periodo").sort_values("periodo")
    fig = px.line(e, x="periodo", y=["valor", "media_movil_3m"], markers=True,
                  labels={"value": UNIDAD.get(elegido, ""), "periodo": "", "variable": ""},
                  color_discrete_sequence=[CATEGORICA[0], CATEGORICA[1]])
    fig.for_each_trace(lambda t: t.update(name={"valor": "Media mensual", "media_movil_3m": "Media móvil 3 meses"}[t.name]))
    mostrar(lineas(fig), "Spark · analitica.evolucion_mensual")
    st.dataframe(e[["periodo", "valor", "valor_mes_anterior", "variacion_pct", "media_movil_3m", "dias_con_datos"]],
                 hide_index=True, use_container_width=True)

# 4 ----------------------------------------------------------------------------------------------
with pest[3]:
    st.markdown("**Correlación entre variables.** Pearson entre las series diarias de la ciudad: `pivot` por "
                "indicador y `corr` de todos los pares en una sola pasada (solo pares con ≥ 30 días comunes).")
    co = tabla("correlaciones")
    vars_ = sorted(set(co["variable_a"]) | set(co["variable_b"]), key=lambda v: ETIQUETA.get(v, v))
    m = pd.DataFrame(index=vars_, columns=vars_, dtype=float)
    for _, r in co.iterrows():
        m.loc[r.variable_a, r.variable_b] = m.loc[r.variable_b, r.variable_a] = r.pearson
    for v in vars_:
        m.loc[v, v] = 1.0
    nombres = [ETIQUETA.get(v, v) for v in vars_]
    fig = px.imshow(m.values.astype(float), x=nombres, y=nombres, zmin=-1, zmax=1,
                    color_continuous_scale=DIVERGENTE, text_auto=".2f", aspect="auto")
    fig.update_traces(hovertemplate="%{y} × %{x}<br>r = %{z:.2f}<extra></extra>", textfont_size=10)
    fig.update_layout(coloraxis_colorbar=dict(title="r"))
    mostrar(fig, "Spark · analitica.correlaciones", alto=620)
    st.markdown("**Relaciones más fuertes**")
    top = co.reindex(co["pearson"].abs().sort_values(ascending=False).index).head(12).copy()
    top["variable_a"] = top["variable_a"].map(lambda v: ETIQUETA.get(v, v))
    top["variable_b"] = top["variable_b"].map(lambda v: ETIQUETA.get(v, v))
    st.dataframe(top, hide_index=True, use_container_width=True)

# 5 ----------------------------------------------------------------------------------------------
with pest[4]:
    st.markdown("**Ranking de zonas con mayor actividad.** Spark SQL con CTE y `LEFT JOIN` por distrito; cada "
                "métrica se normaliza con `MAX() OVER ()` y se ordena con `RANK` y `NTILE(4)`.")
    rz = tabla("ranking_zonas").sort_values("ranking")
    rz_f = por_zona(rz)
    fig = px.bar(rz_f.sort_values("indice_actividad"), x="indice_actividad", y="zona", orientation="h",
                 hover_data={"ranking": True, "eventos": True, "alertas": True, "horas_congestion": True},
                 labels={"indice_actividad": "Índice de actividad (0–100)", "zona": ""})
    fig.update_traces(marker_color=CATEGORICA[0])
    mostrar(barras(fig), "Spark · analitica.ranking_zonas", alto=560)
    st.dataframe(rz_f.drop(columns=["lat", "lon", "zona_id"]), hide_index=True, use_container_width=True)

# 6 ----------------------------------------------------------------------------------------------
with pest[5]:
    st.markdown("**Tendencias por período:** hora del día (laborable / fin de semana), día de la semana y "
                "estación del año.")
    td = tabla("tendencias")
    c1, c2 = st.columns(2)
    disponibles = sorted(td["indicador"].unique(), key=lambda v: ETIQUETA.get(v, v))
    elegido = c1.selectbox("Indicador", disponibles, format_func=lambda v: ETIQUETA.get(v, v), key="ind_tend",
                           index=disponibles.index("no2") if "no2" in disponibles else 0)
    periodo = c2.radio("Período", ["Hora del día", "Día de la semana", "Estación"], horizontal=True)
    t = td[td["indicador"] == elegido]
    if periodo == "Hora del día":
        t = t[t["tipo_periodo"].str.startswith("hora_")].copy()
        t["Tipo de día"] = t["tipo_periodo"].map({"hora_laborable": "Laborable", "hora_fin_de_semana": "Fin de semana"})
        fig = px.line(t.sort_values("orden"), x="orden", y="valor", color="Tipo de día", markers=True,
                      color_discrete_sequence=CATEGORICA, labels={"orden": "Hora", "valor": UNIDAD.get(elegido, "")})
        fig = lineas(fig)
    else:
        t = t[t["tipo_periodo"] == ("dia_semana" if periodo == "Día de la semana" else "estacion")].sort_values("orden")
        fig = barras(px.bar(t, x="periodo", y="valor", labels={"periodo": "", "valor": UNIDAD.get(elegido, "")}))
        fig.update_traces(marker_color=CATEGORICA[0])
    mostrar(fig, "Spark · analitica.tendencias")

# 7 ----------------------------------------------------------------------------------------------
with pest[6]:
    st.markdown("**Detección de anomalías.** Para cada sensor y variable, Spark calcula media y desviación "
                "estándar con funciones de ventana; un día es anómalo si |z| ≥ 3.")
    an = en_periodo(por_tipo(por_zona(tabla("anomalias"))))
    if an.empty:
        st.info("Sin anomalías para esos filtros.")
    else:
        res = an.groupby(["tipo", "variable", "direccion"], as_index=False).size().rename(columns={"size": "dias"})
        res["serie"] = res["tipo"] + " · " + res["variable"]
        res["direccion"] = res["direccion"].map({"alta": "Por encima", "baja": "Por debajo"})
        fig = px.bar(res.sort_values("dias"), x="dias", y="serie", color="direccion", orientation="h",
                     color_discrete_map={"Por encima": ALZA, "Por debajo": BAJA},
                     labels={"dias": "Días anómalos", "serie": "", "direccion": ""})
        mostrar(barras(fig), "Spark · analitica.anomalias", alto=420)
        st.dataframe(an.sort_values("z", key=abs, ascending=False).head(500), hide_index=True,
                     use_container_width=True, height=320)

# 8 ----------------------------------------------------------------------------------------------
with pest[7]:
    st.markdown("**Agrupamiento por categorías.** Categoría y tipo de sensor (maestros de PostgreSQL), tipo de "
                "vía del histórico, severidad de eventos e incidentes de Calle 30.")
    ca = tabla("categorias")
    agr = st.radio("Agrupación", sorted(ca["agrupacion"].unique()), horizontal=True)
    sel = ca[ca["agrupacion"] == agr]
    metrica = st.selectbox("Métrica", sorted(sel["metrica"].unique()))
    sel = sel[sel["metrica"] == metrica].copy()
    sel["subcategoria"] = sel["subcategoria"].fillna("—")
    fig = px.bar(sel, x="categoria", y="valor", color="subcategoria", barmode="group",
                 color_discrete_sequence=CATEGORICA, labels={"categoria": "", "valor": metrica, "subcategoria": ""})
    mostrar(barras(fig), "Spark · analitica.categorias")

# 9 ----------------------------------------------------------------------------------------------
with pest[8]:
    st.markdown("**Comparación histórica entre años.** Para no comparar años incompletos, la variación usa solo "
                "los meses con datos en ambos años (`meses_comparables`).")
    ca = tabla("comparacion_anual")
    var = ca.dropna(subset=["variacion_pct"]).copy()
    var["nombre"] = var["etiqueta"]
    var["sentido"] = var["variacion_pct"].map(lambda v: "Aumenta" if v >= 0 else "Disminuye")
    fig = px.bar(var.sort_values("variacion_pct"), x="variacion_pct", y="nombre", orientation="h", color="sentido",
                 color_discrete_map={"Aumenta": ALZA, "Disminuye": BAJA},
                 hover_data={"anio": True, "valor_meses_comparables": True, "valor_anio_anterior": True,
                             "meses_comparables": True},
                 labels={"variacion_pct": "Variación respecto al año anterior (%)", "nombre": "", "sentido": ""})
    fig.add_vline(x=0, line_color=NEUTRO, line_width=1)
    mostrar(barras(fig), "Spark · analitica.comparacion_anual", alto=480)
    st.dataframe(ca, hide_index=True, use_container_width=True)

# Ejecuciones --------------------------------------------------------------------------------------
with pest[9]:
    st.markdown("Tiempo de cada paso del pipeline, registrado por los propios trabajos de Spark. Es la evidencia "
                "de rendimiento que se usa en la comparación entre tecnologías.")
    ej = tabla("ejecuciones").sort_values("inicio", ascending=False)
    ultimos = ej.drop_duplicates(["trabajo", "paso"])
    fig = px.bar(ultimos.sort_values("segundos"), x="segundos", y="paso", color="trabajo", orientation="h",
                 color_discrete_sequence=CATEGORICA, labels={"segundos": "Segundos", "paso": "", "trabajo": ""})
    mostrar(barras(fig), "PostgreSQL · analitica.ejecuciones (última ejecución de cada paso)", alto=520)
    st.dataframe(ej, hide_index=True, use_container_width=True)
