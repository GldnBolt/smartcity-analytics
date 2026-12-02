"""Consultas obligatorias: se elige la tecnología y la consulta, y se ejecuta en vivo."""
import inspect
from datetime import datetime

import pandas as pd
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.catalogo import CONSULTAS_SPARK, consultas_hive, consultas_postgres
from comun.estilo import aviso_excluido, aviso_fuente, encabezado, resultado
from comun.filtros import actuales
from mongodb.consultas import ConsultasMongo, a_local

MAX_FILAS = 5000

f = actuales()
encabezado("Consultas obligatorias",
           "Elige una tecnología y una consulta. Cada una muestra el código que se ejecuta y de dónde "
           "salen los datos.")


def celda(v):
    """Valores de MongoDB que la tabla no sabe dibujar (documentos, listas) -> texto."""
    return str(v) if isinstance(v, (dict, list)) else v


def tabla_mongo(filas) -> pd.DataFrame:
    df = pd.json_normalize(list(filas))
    for col in df.columns:
        if col.split(".")[-1] in ("ts", "ts_max", "mes"):
            df[col] = df[col].map(lambda v: a_local(v) if isinstance(v, datetime) and pd.notna(v) else v)
        elif df[col].dtype == object:
            df[col] = df[col].map(celda)
    return df


def ejecutar(clave, consulta, fuente: str):
    """Botón de ejecución. `consulta` devuelve un DataFrame; el resultado se conserva en la sesión."""
    if st.button("Ejecutar", type="primary"):
        try:
            with st.spinner("Ejecutando la consulta..."):
                inicio = datetime.now()
                df = consulta()
                st.session_state[clave] = (df, (datetime.now() - inicio).total_seconds())
        except Exception as e:  # noqa: BLE001 - cada motor tiene sus propios errores
            st.session_state.pop(clave, None)
            aviso_fuente(e)
    if clave not in st.session_state:
        return
    df, segundos = st.session_state[clave]
    resultado(len(df), segundos)
    st.dataframe(df.head(MAX_FILAS), hide_index=True, use_container_width=True, height=420)
    nota = f" Se muestran las primeras {MAX_FILAS}; el CSV las incluye todas." if len(df) > MAX_FILAS else ""
    st.caption(f"Fuente: {fuente}.{nota}")
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"), "resultado.csv", "text/csv")


def postgres():
    consultas = consultas_postgres()
    c = st.selectbox("Consulta", consultas, format_func=lambda c: c.titulo,
                     help="Q01–Q10 son las obligatorias; las demás muestran CTE, ventanas, fechas e índices")
    st.markdown(c.descripcion)
    st.code(c.sql, language="sql")
    st.caption("SQL leído de postgres/sql/03_consultas.sql. Usa sus propios períodos: los filtros laterales "
               "no se aplican.")
    ejecutar(("pg", c.codigo), lambda: cx.pg(c.sql), "PostgreSQL")


def mongodb():
    opciones = {
        "1. Lecturas de un sensor específico": "q1_lecturas_sensor",
        "2. Lecturas en un rango de fechas": "q2_lecturas_rango",
        "3. Valores máximos y mínimos registrados": "q3_max_min",
        "4. Eventos críticos detectados": "q4_eventos_criticos",
        "5. Alertas emitidas por zona geográfica": "q5_alertas_por_zona",
        "5b. Alertas cercanas a la Puerta del Sol (geoespacial)": "q5_alertas_cercanas",
        "6. Promedio de mediciones por zona": "q6_promedio_por_zona",
        "7. Promedio por tipo de sensor": "q7_promedio_por_tipo",
        "8. Incidentes registrados por categoría": "q8_incidentes_por_categoria",
        "9. Agregación: evolución mensual con ventanas": "q9_evolucion_mensual",
        "10. Filtros múltiples: tráfico saturado en hora pico": "q10_saturacion_hora_pico",
    }
    elegida = st.selectbox("Consulta", list(opciones))
    metodo = opciones[elegida]
    filtros = dict(f.mongo_sensores)
    args = {}
    nota = "Se aplican los filtros laterales de período, distrito y tipo de sensor."
    try:
        if metodo in ("q1_lecturas_sensor", "q2_lecturas_rango"):
            if metodo == "q1_lecturas_sensor":
                args["sensor"] = st.selectbox("Sensor", datos.sensores_filtrados(f))
            args["limite"] = int(st.number_input("Máximo de filas", 100, MAX_FILAS, 500, step=100))
        elif metodo == "q4_eventos_criticos":
            filtros = dict(f.mongo, tipo_evento=list(f.eventos) or None)
            nota = "Se aplican los filtros laterales de período, distrito y tipo de evento."
            args["limite"] = int(st.number_input("Máximo de filas", 100, MAX_FILAS, 200, step=100))
        elif metodo == "q5_alertas_cercanas":
            filtros = {}
            nota = "Consulta geoespacial: busca por radio y no usa los filtros laterales."
            args["radio_m"] = st.slider("Radio (metros)", 500, 10000, 3000, step=500)
        elif metodo == "q8_incidentes_por_categoria":
            filtros = {k: f.mongo[k] for k in ("desde", "hasta")}
            nota = "Solo se aplica el período: los incidentes no son sensores y se ubican por vía."
        elif metodo == "q9_evolucion_mensual":
            args["variable"] = st.selectbox("Variable", ["no2", "pm10", "pm25", "temperatura", "humedad",
                                                         "intensidad", "consumo_kwh"])
            st.caption("La columna del año anterior solo tiene valores si el período supera 12 meses.")
        elif metodo == "q10_saturacion_hora_pico":
            if not f.incluye("trafico"):
                aviso_excluido("tráfico, que es lo que consulta esta pregunta")
                return
            filtros = dict(f.mongo)
            nota = "Se aplican período y distrito; la consulta siempre usa sensores de tráfico."
            args["carga_min"] = st.slider("Carga mínima (%)", 0, 100, 70)
            args["ocupacion_min"] = st.slider("Ocupación mínima (%)", 0, 100, 20)
    except Exception as e:  # noqa: BLE001
        aviso_fuente(e)
        return
    with st.expander("Ver el código (PyMongo)"):
        st.code(inspect.getsource(getattr(ConsultasMongo, metodo)), language="python")
    st.caption(nota)
    todos = {**filtros, **args}
    ejecutar(("mongo", metodo, repr(todos)),
             lambda: tabla_mongo(getattr(cx.mongo(), metodo)(**todos)), "MongoDB")


def hadoop():
    consultas = consultas_hive(f.desde.year * 100 + f.desde.month, f.hasta.year * 100 + f.hasta.month)
    elegida = st.selectbox("Pregunta", list(consultas))
    sql = consultas[elegida]
    st.code(inspect.cleandoc("\n" + sql), language="sql")
    st.caption("Sobre el CSV del histórico, Hive tarda varios minutos. Requiere el clúster encendido.")
    ejecutar(("hive-consultas", sql), lambda: cx.hive(sql)[0], "Hadoop · Hive sobre archivos en HDFS")


def spark():
    elegida = st.selectbox("Consulta", CONSULTAS_SPARK, format_func=lambda c: c[0])
    tabla = elegida[1]
    st.caption("Spark procesa en lote sobre YARN (spark/jobs/analisis.py) y guarda cada resultado en "
               "PostgreSQL; aquí se lee esa tabla completa. Los gráficos están en la página Análisis Spark.")
    ejecutar(("spark", tabla), lambda: datos.analitica(tabla), f"Spark · analitica.{tabla}")


TECNOLOGIAS = {"PostgreSQL": postgres, "MongoDB": mongodb, "Hadoop (Hive)": hadoop, "Spark": spark}
TECNOLOGIAS[st.radio("Tecnología", list(TECNOLOGIAS), horizontal=True)]()
