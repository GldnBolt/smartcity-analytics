"""SmartCity Analytics — dashboard integrado (Streamlit).

    docker compose up -d dashboard      ->  http://localhost:8501

Une las cuatro tecnologías del proyecto: PostgreSQL, MongoDB, Hadoop/Hive y los resultados de
Spark. Los filtros de la barra lateral (período y distritos) se aplican a todas las páginas.
"""
import streamlit as st

st.set_page_config(page_title="SmartCity Analytics · Madrid", page_icon="🏙️", layout="wide")

from comun.filtros import barra_lateral  # noqa: E402  (después de set_page_config)

paginas = {
    "Panorama": [
        st.Page("paginas/inicio.py", title="Resumen", icon="🏙️", default=True),
    ],
    "Consultas": [
        st.Page("paginas/consultas.py", title="Consultas obligatorias", icon="🔎"),
    ],
    "Indicadores urbanos": [
        st.Page("paginas/movilidad.py", title="Movilidad", icon="🚦"),
        st.Page("paginas/ambiente.py", title="Ambiente", icon="🌿"),
        st.Page("paginas/energia.py", title="Energía", icon="⚡"),
        st.Page("paginas/iot.py", title="Sensores IoT", icon="📡"),
    ],
    "Big Data": [
        st.Page("paginas/spark.py", title="Análisis Spark", icon="✨"),
        st.Page("paginas/hadoop.py", title="Hadoop y Hive", icon="🐘"),
        st.Page("paginas/comparacion.py", title="Comparación tecnológica", icon="⚖️"),
    ],
}

barra_lateral()
st.navigation(paginas).run()
