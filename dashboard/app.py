"""SmartCity Analytics — dashboard integrado (Streamlit).

    docker compose up -d dashboard      ->  http://localhost:8501

Une las cuatro tecnologías del proyecto: PostgreSQL, MongoDB, Hadoop/Hive y los resultados de
Spark. Los filtros de la barra lateral (período, distritos, tipo de sensor y tipo de evento) se
aplican a todas las páginas.
"""
import streamlit as st

st.set_page_config(page_title="SmartCity Analytics · Madrid", layout="wide")

from comun.estilo import aplicar_css  # noqa: E402  (después de set_page_config)
from comun.filtros import barra_lateral  # noqa: E402

paginas = {
    "Panorama": [
        st.Page("paginas/inicio.py", title="Resumen", default=True),
    ],
    "Consultas": [
        st.Page("paginas/consultas.py", title="Consultas obligatorias"),
    ],
    "Indicadores urbanos": [
        st.Page("paginas/movilidad.py", title="Movilidad"),
        st.Page("paginas/ambiente.py", title="Ambiente"),
        st.Page("paginas/energia.py", title="Energía"),
        st.Page("paginas/iot.py", title="Sensores IoT"),
    ],
    "Big Data": [
        st.Page("paginas/spark.py", title="Análisis Spark"),
        st.Page("paginas/hadoop.py", title="Hadoop y Hive"),
        st.Page("paginas/comparacion.py", title="Comparación tecnológica"),
    ],
}

aplicar_css()
barra_lateral()
st.navigation(paginas).run()
