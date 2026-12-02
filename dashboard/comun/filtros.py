"""Filtros globales (barra lateral), compartidos por todas las páginas."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import streamlit as st

from comun.conexiones import ErrorFuente, pg

FECHA_MIN, FECHA_MAX = date(2024, 1, 1), date(2025, 12, 31)

TIPOS_SENSOR = {"calidad_aire": "Calidad del aire", "clima": "Clima", "trafico": "Tráfico",
                "ruido": "Ruido", "energia": "Energía", "estacionamiento": "Estacionamiento"}
TIPOS_EVENTO = {"episodio_contaminacion": "Episodio de contaminación", "congestion": "Congestión",
                "lluvia_intensa": "Lluvia intensa", "calor_extremo": "Calor extremo",
                "pico_consumo": "Pico de consumo", "dato_no_validado": "Dato no validado",
                "sensor_sin_datos": "Sensor sin datos"}
TIPOS_AMBIENTE = ("calidad_aire", "clima", "ruido")


@dataclass(frozen=True)
class Filtros:
    desde: date
    hasta: date              # inclusive
    zonas: tuple[str, ...]   # nombres de distrito; vacío = todos
    tipos: tuple[str, ...] = ()     # tipos de sensor; vacío = todos
    eventos: tuple[str, ...] = ()   # tipos de evento; vacío = todos

    @property
    def mongo(self) -> dict:
        """Período y distritos para mongodb/consultas.py (hasta es exclusivo, en hora local)."""
        return dict(desde=datetime.combine(self.desde, datetime.min.time()),
                    hasta=datetime.combine(self.hasta + timedelta(days=1), datetime.min.time()),
                    zona=list(self.zonas) or None)

    @property
    def mongo_sensores(self) -> dict:
        """Lo anterior más el tipo de sensor, para lecturas y alertas. Las consultas que ya fijan
        un tipo (consumo, tráfico saturado) usan `mongo` y comprueban `incluye()`."""
        return {**self.mongo, "tipo": list(self.tipos) or None}

    @property
    def pg(self) -> dict:
        """Parámetros SQL: %(desde)s, %(hasta)s (exclusivo), %(zonas)s y %(tipos)s (NULL = todos)."""
        return dict(desde=self.desde, hasta=self.hasta + timedelta(days=1),
                    zonas=list(self.zonas) or None, tipos=list(self.tipos) or None)

    def incluye(self, tipo: str) -> bool:
        return not self.tipos or tipo in self.tipos

    def seleccion(self, tipos: tuple[str, ...]) -> tuple[str, ...]:
        """De `tipos`, los que deja pasar el filtro de tipo de sensor."""
        return tuple(t for t in tipos if self.incluye(t))

    @property
    def descripcion(self) -> str:
        partes = [f"{self.desde:%d/%m/%Y} – {self.hasta:%d/%m/%Y}",
                  ", ".join(self.zonas) if self.zonas else "todos los distritos"]
        if self.tipos:
            partes.append("sensores: " + ", ".join(TIPOS_SENSOR[t].lower() for t in self.tipos))
        if self.eventos:
            partes.append("eventos: " + ", ".join(TIPOS_EVENTO[e].lower() for e in self.eventos))
        return " · ".join(partes)


@st.cache_data(ttl=3600, show_spinner=False)
def distritos() -> list[str]:
    return pg("SELECT nombre FROM distritos ORDER BY codigo")["nombre"].tolist()


def barra_lateral() -> Filtros:
    st.sidebar.header("Filtros")
    rango = st.sidebar.date_input("Período", value=(FECHA_MIN, FECHA_MAX), min_value=FECHA_MIN,
                                  max_value=FECHA_MAX, format="DD/MM/YYYY", key="f_rango")
    desde, hasta = (rango if isinstance(rango, tuple) and len(rango) == 2 else (FECHA_MIN, FECHA_MAX))
    try:
        opciones = distritos()
    except ErrorFuente:
        opciones = []
    zonas = st.sidebar.multiselect("Distritos", opciones, key="f_zonas",
                                   placeholder="Todos los distritos")
    tipos = st.sidebar.multiselect("Tipo de sensor", list(TIPOS_SENSOR), key="f_tipos",
                                   format_func=TIPOS_SENSOR.get, placeholder="Todos los tipos",
                                   help="Sensores, lecturas y alertas")
    eventos = st.sidebar.multiselect("Tipo de evento", list(TIPOS_EVENTO), key="f_eventos",
                                     format_func=TIPOS_EVENTO.get, placeholder="Todos los eventos",
                                     help="Eventos detectados (MongoDB y su distribución geográfica en Spark)")
    st.sidebar.divider()
    if st.sidebar.button("Actualizar datos", use_container_width=True,
                         help="Vacía la caché y vuelve a consultar las bases de datos"):
        st.cache_data.clear()
        st.rerun()
    st.sidebar.caption("Las consultas se guardan en caché 10 minutos.")
    f = Filtros(desde, hasta, tuple(zonas), tuple(tipos), tuple(eventos))
    st.session_state["filtros"] = f
    return f


def actuales() -> Filtros:
    return st.session_state.get("filtros") or Filtros(FECHA_MIN, FECHA_MAX, ())
