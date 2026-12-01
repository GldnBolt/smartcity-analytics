"""Hadoop y Hive: estado del clúster (HDFS, YARN) y consultas Hive sobre el Data Lake."""
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun.estilo import CATEGORICA, aviso_fuente, barras, encabezado, kpi, mostrar
from comun.filtros import actuales

f = actuales()
encabezado("🐘 Hadoop y Hive", "Almacenamiento distribuido (HDFS), gestor de recursos (YARN) y consultas SQL "
                               "sobre el histórico con Hive.")

# ---------------------------------------------------------------- HDFS
st.subheader("HDFS")
try:
    fs = cx.hdfs_jmx("FSNamesystemState")
    nn = cx.hdfs_jmx("FSNamesystem")
    c = st.columns(5)
    kpi(c[0], "DataNodes vivos", fs.get("NumLiveDataNodes"), "", f"{fs.get('NumDeadDataNodes', 0)} caídos")
    kpi(c[1], "Datos en HDFS", fs.get("CapacityUsed", 0) / 1e9, "GB", "Incluye las réplicas", decimales=2)
    kpi(c[2], "Bloques", fs.get("BlocksTotal"), "", "Tamaño de bloque: 128 MB")
    kpi(c[3], "Archivos", fs.get("FilesTotal"))
    kpi(c[4], "Bloques sub-replicados", nn.get("UnderReplicatedBlocks", 0), "", "Replicación configurada: 2")

    capas = []
    for capa in ("raw", "landing", "processed", "analytics"):
        for st_ in cx.hdfs_listar(f"/smartcity/{capa}"):
            ruta = f"/smartcity/{capa}/{st_['pathSuffix']}"
            r = cx.hdfs_resumen(ruta)
            capas.append({"capa": capa, "ruta": ruta, "MB": r["length"] / 1e6,
                          "MB con réplicas": r["spaceConsumed"] / 1e6, "archivos": r["fileCount"]})
    capas = pd.DataFrame(capas)
    col1, col2 = st.columns([3, 2])
    with col1:
        g = capas.groupby("capa", as_index=False)[["MB", "MB con réplicas"]].sum()
        fig = px.bar(g, x="capa", y="MB", labels={"capa": "Capa del Data Lake", "MB": "MB (sin réplicas)"},
                     category_orders={"capa": ["raw", "landing", "processed", "analytics"]},
                     title="Tamaño por capa")
        fig.update_traces(marker_color=CATEGORICA[0])
        mostrar(barras(fig), "Hadoop · WebHDFS (GETCONTENTSUMMARY)")
    with col2:
        st.dataframe(capas.sort_values("MB", ascending=False), hide_index=True, use_container_width=True,
                     height=380, column_config={"MB": st.column_config.NumberColumn(format="%.1f"),
                                                "MB con réplicas": st.column_config.NumberColumn(format="%.1f")})
except cx.ErrorFuente as e:
    aviso_fuente(e)

# ---------------------------------------------------------------- YARN
st.subheader("YARN")
try:
    m = cx.yarn("metrics")["clusterMetrics"]
    c = st.columns(4)
    kpi(c[0], "NodeManagers activos", m["activeNodes"])
    kpi(c[1], "Memoria del clúster", m["totalMB"] / 1024, "GB")
    kpi(c[2], "Núcleos virtuales", m["totalVirtualCores"])
    kpi(c[3], "Aplicaciones completadas", m["appsCompleted"])
    apps = (cx.yarn("apps").get("apps") or {}).get("app", [])
    if apps:
        a = pd.DataFrame(apps)[["name", "applicationType", "state", "finalStatus", "startedTime", "elapsedTime",
                                "allocatedMB", "runningContainers"]]
        a["startedTime"] = pd.to_datetime(a["startedTime"], unit="ms")
        a["minutos"] = a.pop("elapsedTime") / 60000
        st.dataframe(a.sort_values("startedTime", ascending=False), hide_index=True, use_container_width=True,
                     column_config={"name": "Aplicación", "applicationType": "Tipo", "state": "Estado",
                                    "finalStatus": "Resultado", "startedTime": "Inicio",
                                    "minutos": st.column_config.NumberColumn("Minutos", format="%.1f")})
        st.caption("Hadoop · API REST del ResourceManager: trabajos ejecutados en el clúster (Spark). Hive no aparece: "
                   "ejecuta Tez en modo local dentro de HiveServer2.")
except cx.ErrorFuente as e:
    aviso_fuente(e)

# ---------------------------------------------------------------- Hive
st.subheader("Consultas Hive")
st.markdown("Hive 4 compila cada consulta a un DAG de Tez que lee los archivos de HDFS (en modo local, dentro de "
            "HiveServer2). Sobre el CSV del histórico tarda minutos: las consultas se ejecutan solo al pulsar el botón.")

anio_desde, anio_hasta = f.desde.year * 100 + f.desde.month, f.hasta.year * 100 + f.hasta.month
CONSULTAS = {
    "¿Cuántas mediciones existen por sensor?": """
        SELECT id AS punto_medida, COUNT(*) AS mediciones
        FROM trafico_historico GROUP BY id ORDER BY mediciones DESC LIMIT 20""",
    "¿Cuál sensor produjo mayor cantidad de datos?": """
        SELECT id AS punto_medida, tipo_elem, COUNT(*) AS mediciones
        FROM trafico_historico GROUP BY id, tipo_elem ORDER BY mediciones DESC LIMIT 1""",
    "¿Cuál es la temperatura promedio histórica?": """
        SELECT ROUND(AVG(valor), 2) AS temperatura_promedio, MIN(valor) AS minima, MAX(valor) AS maxima,
               COUNT(*) AS mediciones, COUNT(DISTINCT sensor_id) AS estaciones
        FROM lecturas_iot WHERE tipo = 'clima' AND variable = 'temperatura'""",
    "¿Cuál es la cantidad de eventos por zona?": """
        SELECT zona, COUNT(*) AS eventos,
               SUM(CASE WHEN severidad IN ('alta', 'critica') THEN 1 ELSE 0 END) AS graves
        FROM eventos_iot GROUP BY zona ORDER BY eventos DESC""",
    "¿Cuál es el comportamiento de los sensores en el período elegido?": f"""
        SELECT anio, mes, COUNT(*) AS mediciones, COUNT(DISTINCT id) AS sensores,
               ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 1) AS intensidad_media,
               ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 1) AS carga_media
        FROM trafico_historico
        WHERE anio * 100 + mes BETWEEN {anio_desde} AND {anio_hasta}
        GROUP BY anio, mes ORDER BY anio, mes""",
}

elegida = st.selectbox("Pregunta", list(CONSULTAS))
sql = CONSULTAS[elegida]
with st.expander("Ver HiveQL"):
    st.code(sql.strip(), language="sql")
clave = ("hive", elegida, sql)
if st.button("Ejecutar en Hive", type="primary", icon="▶️"):
    try:
        with st.spinner("Hive está ejecutando la consulta en el clúster..."):
            df, seg = cx.hive(sql)
        st.session_state[clave] = (df, seg, datetime.now())
    except Exception as e:  # noqa: BLE001 - errores de Thrift/Hive
        aviso_fuente(e)
if clave in st.session_state:
    df, seg, cuando = st.session_state[clave]
    st.success(f"{len(df)} filas en {seg:.1f} s (ejecutada a las {cuando:%H:%M:%S})")
    st.dataframe(df, hide_index=True, use_container_width=True)
    if {"anio", "mes", "intensidad_media"} <= set(df.columns) and len(df) > 1:
        df["periodo"] = pd.to_datetime(dict(year=df.anio, month=df.mes, day=1))
        fig = px.bar(df, x="periodo", y="mediciones", labels={"periodo": "", "mediciones": "Mediciones"})
        fig.update_traces(marker_color=CATEGORICA[0])
        mostrar(barras(fig), "Hive · trafico_historico (poda de particiones anio/mes)")
    elif {"zona", "eventos"} <= set(df.columns):
        fig = px.bar(df.sort_values("eventos"), x="eventos", y="zona", orientation="h",
                     labels={"eventos": "Eventos", "zona": ""})
        fig.update_traces(marker_color=CATEGORICA[0])
        mostrar(barras(fig), "Hive · eventos_iot (Parquet en HDFS)", alto=520)
