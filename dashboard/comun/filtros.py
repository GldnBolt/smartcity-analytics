"""Filtros globales (barra lateral), compartidos por todas las páginas."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import streamlit as st

from comun.conexiones import ErrorFuente, pg

FECHA_MIN, FECHA_MAX = date(2024, 1, 1), date(2025, 12, 31)


@dataclass(frozen=True)
class Filtros:
    desde: date
    hasta: date              # inclusive
    zonas: tuple[str, ...]   # nombres de distrito; vacío = todos

    @property
    def mongo(self) -> dict:
        """Argumentos para mongodb/consultas.py (hasta es exclusivo, en hora local)."""
        return dict(desde=datetime.combine(self.desde, datetime.min.time()),
                    hasta=datetime.combine(self.hasta + timedelta(days=1), datetime.min.time()),
                    zona=list(self.zonas) or None)

    @property
    def pg(self) -> dict:
        """Parámetros para consultas SQL: %(desde)s, %(hasta)s (exclusivo), %(zonas)s (NULL = todas)."""
        return dict(desde=self.desde, hasta=self.hasta + timedelta(days=1),
                    zonas=list(self.zonas) or None)

    @property
    def descripcion(self) -> str:
        z = ", ".join(self.zonas) if self.zonas else "todos los distritos"
        return f"{self.desde:%d/%m/%Y} – {self.hasta:%d/%m/%Y} · {z}"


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
    st.sidebar.divider()
    if st.sidebar.button("Actualizar datos", icon="🔄", use_container_width=True,
                         help="Vacía la caché y vuelve a consultar las bases de datos"):
        st.cache_data.clear()
        st.rerun()
    st.sidebar.caption("Las consultas se guardan en caché 10 minutos.")
    f = Filtros(desde, hasta, tuple(zonas))
    st.session_state["filtros"] = f
    return f


def actuales() -> Filtros:
    return st.session_state.get("filtros") or Filtros(FECHA_MIN, FECHA_MAX, ())
