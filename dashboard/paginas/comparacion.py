"""Comparación tecnológica: matriz, justificación por estructura/volumen/procesamiento,
experimentos (la misma pregunta en las cuatro tecnologías) y conclusiones."""
import pandas as pd
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import CATEGORICA, aviso_fuente, barras, encabezado, mostrar

COLOR = {"PostgreSQL": CATEGORICA[0], "MongoDB": CATEGORICA[1], "Hive": CATEGORICA[2], "Spark": CATEGORICA[3],
         "HDFS": CATEGORICA[2]}

encabezado("⚖️ Comparación tecnológica",
           "Por qué cada dato vive en una tecnología distinta, y qué dicen las mediciones.")

# ---------------------------------------------------------------- matriz
st.subheader("Matriz comparativa")
MATRIZ = pd.DataFrame({
    "Criterio": ["Modelo de datos", "Esquema", "Estructura ideal", "Volumen cómodo", "Consultas", "Consistencia",
                 "Escalabilidad", "Latencia típica", "Índices", "Procesamiento", "En este proyecto"],
    "PostgreSQL": ["Relacional (tablas, FK)", "Rígido, 3FN, restricciones y triggers", "Estructurados y relacionados",
                   "GB, millones de filas", "SQL completo: joins, CTE, ventanas", "ACID, transacciones",
                   "Vertical (+ particiones)", "Milisegundos", "B-tree, particiones anuales", "OLTP y analítica moderada",
                   "Maestros, transporte EMT, resúmenes diarios y resultados analíticos"],
    "MongoDB": ["Documentos JSON (BSON)", "Flexible, validado con $jsonSchema", "Semiestructurados, variables por sensor",
                "GB a TB, millones de documentos", "Pipelines de agregación, geoespacial, texto",
                "ACID por documento", "Horizontal (sharding)", "Milisegundos", "Compuestos, 2dsphere, parciales, texto",
                "Operacional y agregaciones", "Lecturas IoT, alertas, eventos e incidentes"],
    "Hadoop/Hive": ["Archivos distribuidos (HDFS) + tablas externas", "Al leer (schema-on-read)",
                    "Históricos crudos, archivos grandes", "TB a PB", "HiveQL (SQL por lotes)",
                    "Escritura única, sin transacciones", "Horizontal (más DataNodes)", "Segundos a minutos",
                    "Particiones (carpetas anio/mes)", "Lotes con Tez (aquí en modo local)", "Data Lake: histórico de tráfico raw/landing/processed"],
    "Spark": ["DataFrames distribuidos en memoria", "Inferido o declarado al leer", "Cualquier formato (Parquet, CSV, JDBC, Mongo)",
              "TB a PB", "DataFrames y Spark SQL", "No es un almacén", "Horizontal (más executors en YARN)",
              "Segundos", "Poda de particiones, estadísticas de Parquet", "Lotes en memoria, analítica avanzada",
              "ETL al Data Lake, mediciones diarias y los 9 análisis"],
})
st.dataframe(MATRIZ, hide_index=True, use_container_width=True, height=440)

# ---------------------------------------------------------------- justificación
st.subheader("Justificación")
c1, c2, c3 = st.columns(3)
c1.markdown("""**Por estructura**

- Territorio, sensores, variables, umbrales y transporte tienen relaciones fijas y reglas de integridad:
  **PostgreSQL** (3FN, FK, triggers).
- Cada estación mide variables distintas (una estación de aire mide 4, otra 11): un documento por
  lectura en **MongoDB** evita columnas nulas y migraciones.
- El histórico de tráfico llega como CSV mensuales que no se modifican: archivos en **HDFS**, esquema al leer con **Hive**.""")
c2.markdown("""**Por volumen**

- Maestros y transporte: ~2,7 M filas, caben con holgura en **PostgreSQL**.
- Lecturas IoT: 2,1 M documentos con índices compuestos y geoespaciales en **MongoDB**.
- Histórico de tráfico: 314 M registros y 17,4 GB de CSV, varias veces el tamaño de todo lo demás. Se reparte en bloques de
  128 MB entre 3 DataNodes con replicación 2 (**HDFS**) en lugar de indexarlo en una base de datos.""")
c3.markdown("""**Por procesamiento**

- Consultas puntuales e interactivas (dashboard, API): **PostgreSQL** y **MongoDB**, con índices.
- Recorridos completos por lotes sobre el histórico: **Hive** (SQL sobre archivos) y **Spark**
  (en memoria, sobre YARN).
- **Spark** une todo: lee HDFS, MongoDB y PostgreSQL, procesa en paralelo y devuelve resultados pequeños a PostgreSQL.""")

# ---------------------------------------------------------------- experimentos
st.subheader("Comparación experimental")
EXPERIMENTOS = {"E1": "E1 · Consulta puntual: NO2 medio del sensor AIR-008 el 15/01/2025",
                "E2": "E2 · Agregación global: promedio de cada variable IoT (8,8 M observaciones)",
                "E3": "E3 · Escaneo masivo: intensidad media mensual del histórico de tráfico"}
try:
    b = datos.analitica("benchmark")
except cx.ErrorFuente as e:
    aviso_fuente(cx.ErrorFuente("Aún no hay mediciones. Ejecuta: docker compose --profile dashboard run --rm "
                                "dashboard python -m comparacion.benchmark  y  .\\hadoop.ps1 spark -Job benchmark"))
    st.stop()

b["segundos"] = pd.to_numeric(b["segundos"])
medidas = b[b["variante"] != "no aplica"]
med = (medidas.groupby(["experimento", "tecnologia", "variante"], as_index=False)
       .agg(segundos=("segundos", "median"), repeticiones=("repeticion", "count"), resultado=("resultado", "first")))
med["etiqueta"] = med["tecnologia"] + " · " + med["variante"]
med["tiempo"] = med["segundos"].map(lambda s: f"{s * 1000:.0f} ms" if s < 1 else f"{s:.1f} s")

for exp, titulo in EXPERIMENTOS.items():
    m = med[med["experimento"] == exp].sort_values("segundos")
    if m.empty:
        continue
    st.markdown(f"**{titulo}**")
    col1, col2 = st.columns([3, 2])
    with col1:
        fig = px.bar(m, x="segundos", y="etiqueta", color="tecnologia", orientation="h", log_x=True,
                     color_discrete_map=COLOR, text="tiempo",
                     hover_data={"resultado": True, "repeticiones": True, "segundos": ":.4f"},
                     labels={"segundos": "Segundos (mediana, escala logarítmica)", "etiqueta": "", "tecnologia": ""})
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_layout(showlegend=False, margin_r=70)   # espacio para la etiqueta de la barra más larga
        mostrar(barras(fig), "PostgreSQL · analitica.benchmark", alto=90 + 55 * len(m))
    with col2:
        st.dataframe(m[["tecnologia", "variante", "tiempo", "resultado"]], hide_index=True,
                     use_container_width=True)
        na = b[(b["experimento"] == exp) & (b["variante"] == "no aplica")]
        for _, r in na.iterrows():
            st.caption(f"**{r.tecnologia}: no aplica.** {r.resultado}")

st.caption("Mediana de 3 ejecuciones tras un calentamiento (las lecturas de CSV, una sola ejecución). Docker "
           "Desktop con 8 GB; Spark con 3 executors de 512 MB. Histórico completo: 24 meses, 314 M registros, "
           "17,4 GB de CSV.")

# ---------------------------------------------------------------- almacenamiento
st.subheader("Almacenamiento")
try:
    a = datos.analitica("almacenamiento")
    a["MB"] = pd.to_numeric(a["bytes_total"]) / 1e6
    a["etiqueta"] = a["tecnologia"] + " · " + a["descripcion"]
    fig = px.bar(a.sort_values("MB"), x="MB", y="etiqueta", color="tecnologia", orientation="h",
                 color_discrete_map=COLOR, hover_data={"registros": True, "objeto": True},
                 labels={"MB": "MB ocupados (con índices; en HDFS con sus 2 réplicas)", "etiqueta": "", "tecnologia": ""})
    fig.update_layout(showlegend=False)
    mostrar(barras(fig), "PostgreSQL (pg_total_relation_size), MongoDB (collStats), HDFS (WebHDFS)", alto=460)
except cx.ErrorFuente as e:
    aviso_fuente(e)

# ---------------------------------------------------------------- conclusiones
st.subheader("Conclusiones")
st.markdown("""
Medido sobre el histórico completo (24 meses, 314 M registros) con Docker limitado a 8 GB:

1. **Los índices dominan las consultas puntuales.** En E1, PostgreSQL (0,9 ms) y MongoDB (1,9 ms) responden
   entre 300 y 1 000 veces antes que Spark (0,6 s) y Hive (0,9 s), que no tienen índices: aun con poda de
   particiones abren archivos, y Spark paga además la planificación de tareas en YARN, un costo fijo que
   varía con la carga de la máquina.
2. **Preagregar es la optimización más efectiva.** En E2, PostgreSQL responde en 92 ms a partir de 572 mil
   resúmenes diarios. MongoDB recorre los 2,1 M documentos y tarda 8,2 s (89 veces más) con el mismo
   resultado (NO2 = 22,821). Esos resúmenes los produce Spark.
3. **Con volumen, la distribución y el formato importan más que el lenguaje.** En E3, la misma pregunta
   tarda 24,7 min en Hive sobre CSV, 85 s en Spark sobre el mismo CSV y 2,3 s en Spark sobre el Parquet
   preagregado, con el mismo resultado (351,64 veh/h en enero de 2024).
   - Spark gana a Hive ×17: reparte la lectura entre 3 executors y procesa en memoria, mientras Hive corre
     Tez en una sola JVM. La ventaja crecía con el volumen (×9,5 con 4 meses).
   - Del CSV al Parquet (×38) actúan el formato columnar comprimido y la preagregación: el Parquet ocupa
     30 veces menos en HDFS (1,27 GB frente a 37,4 GB con réplicas).
4. **Volumen: cada dato en su sitio.** Las lecturas IoT ocupan 268 MB en MongoDB (documentos e índices) y
   61 MB como Parquet en HDFS (30 MB por copia, con 2 réplicas). MongoDB las sirve en milisegundos al
   dashboard; el Parquet sirve para los recorridos completos. El histórico de 15 minutos no va a PostgreSQL
   ni a MongoDB: sus índices multiplicarían el espacio para un dato que solo se lee en lote.
5. **La arquitectura combinada usa cada tecnología en su punto fuerte.** PostgreSQL aporta integridad y
   consultas relacionales. MongoDB, un esquema flexible y respuestas inmediatas para el IoT. HDFS,
   almacenamiento barato, replicado y escalable. Spark, procesamiento distribuido que une las tres y deja
   resultados pequeños listos para consultar.
""")
