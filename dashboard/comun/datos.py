"""Consultas del dashboard, con caché. Cada función indica la tecnología que consulta.

Los filtros (período, distritos, tipo de sensor y tipo de evento) llegan como `Filtros`; en SQL
se aplican con parámetros del driver (nunca concatenando texto): %(desde)s, %(hasta)s
(exclusivo), %(zonas)s y %(tipos)s (NULL = todos).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from comun.conexiones import mongo, pg
from comun.filtros import FECHA_MIN, Filtros
from comun.periodos import periodos_a_comparar

TTL = 600
FILTRO_ZONA = "(%(zonas)s::text[] IS NULL OR d.nombre = ANY(%(zonas)s))"
FILTRO_TIPO = "(%(tipos)s::text[] IS NULL OR {col} = ANY(%(tipos)s))"


# ================================================================ PostgreSQL
@st.cache_data(ttl=TTL, show_spinner=False)
def pg_kpis(f: Filtros) -> dict:
    sensores = pg(f"""
        SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE s.estado = 'activo') AS activos,
               COUNT(DISTINCT s.tipo_sensor) AS tipos
        FROM sensores s JOIN ubicaciones u USING (id_ubicacion) JOIN distritos d ON d.id = u.id_distrito
        WHERE {FILTRO_ZONA} AND {FILTRO_TIPO.format(col="s.tipo_sensor")}""", f.pg).iloc[0]
    # La demanda de la EMT es por línea, no por distrito: el filtro de distritos no se aplica.
    emt = pg("""
        SELECT COALESCE(SUM(viajeros), 0) AS viajeros, COUNT(DISTINCT id_ruta) AS lineas,
               COUNT(DISTINCT fecha) AS dias
        FROM demanda_ruta WHERE fecha >= %(desde)s AND fecha < %(hasta)s""", f.pg).iloc[0]
    return {"sensores": int(sensores.total), "sensores_activos": int(sensores.activos),
            "tipos_sensor": int(sensores.tipos), "viajeros_emt": int(emt.viajeros),
            "lineas_emt": int(emt.lineas),
            "viajeros_dia": float(emt.viajeros) / emt.dias if emt.dias else None}


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_sensores(f: Filtros) -> pd.DataFrame:
    return pg(f"""
        SELECT v.codigo, v.nombre_sensor AS nombre, v.tipo_sensor, v.nombre_categoria AS categoria,
               v.estado, v.fuente_datos, v.nombre_zona AS barrio, v.distrito, v.nombre_organismo AS organismo,
               v.latitud::float8 AS lat, v.longitud::float8 AS lon
        FROM vw_resumen_sensores v JOIN distritos d ON d.id = v.id_distrito
        WHERE {FILTRO_ZONA} AND {FILTRO_TIPO.format(col="v.tipo_sensor")}
        ORDER BY v.codigo""", f.pg)


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_serie_diaria(f: Filtros, tipo: str, variable: str) -> pd.DataFrame:
    """Serie diaria de una variable (media de los sensores) desde mediciones_diarias,
    la tabla que produce Spark."""
    return pg(f"""
        SELECT m.fecha, AVG(m.promedio)::float8 AS promedio, MAX(m.maximo)::float8 AS maximo,
               SUM(m.promedio * m.n_lecturas)::float8 AS total_estimado,
               COUNT(DISTINCT m.id_sensor) AS sensores
        FROM mediciones_diarias m
        JOIN variables v ON v.id = m.id_variable
        JOIN sensores s ON s.id_sensor = m.id_sensor
        JOIN ubicaciones u ON u.id_ubicacion = s.id_ubicacion
        JOIN distritos d ON d.id = u.id_distrito
        WHERE v.tipo_sensor = %(tipo)s AND v.codigo = %(variable)s
          AND m.fecha >= %(desde)s AND m.fecha < %(hasta)s AND {FILTRO_ZONA}
        GROUP BY m.fecha ORDER BY m.fecha""", {**f.pg, "tipo": tipo, "variable": variable})


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_por_distrito(f: Filtros, tipo: str, variable: str) -> pd.DataFrame:
    return pg(f"""
        SELECT d.nombre AS distrito, AVG(m.promedio)::float8 AS promedio,
               COUNT(DISTINCT m.id_sensor) AS sensores, SUM(m.n_lecturas)::bigint AS lecturas
        FROM mediciones_diarias m
        JOIN variables v ON v.id = m.id_variable
        JOIN sensores s ON s.id_sensor = m.id_sensor
        JOIN ubicaciones u ON u.id_ubicacion = s.id_ubicacion
        JOIN distritos d ON d.id = u.id_distrito
        WHERE v.tipo_sensor = %(tipo)s AND v.codigo = %(variable)s
          AND m.fecha >= %(desde)s AND m.fecha < %(hasta)s AND {FILTRO_ZONA}
        GROUP BY d.nombre ORDER BY promedio DESC""", {**f.pg, "tipo": tipo, "variable": variable})


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_unidad_umbral(tipo: str, variable: str) -> dict:
    df = pg("""
        SELECT v.unidad, u.advertencia::float8 AS advertencia, u.critico::float8 AS critico, u.referencia
        FROM variables v LEFT JOIN umbrales u ON u.id_variable = v.id AND u.periodo = 'diario'
        WHERE v.tipo_sensor = %s AND v.codigo = %s""", (tipo, variable))
    return df.iloc[0].to_dict() if len(df) else {}


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_demanda_hora(f: Filtros) -> pd.DataFrame:
    """Perfil horario de viajeros EMT: media por día de la suma de todas las líneas."""
    return pg("""
        WITH por_dia AS (
            SELECT fecha, hora, SUM(viajeros) AS viajeros
            FROM demanda_ruta WHERE fecha >= %(desde)s AND fecha < %(hasta)s
            GROUP BY fecha, hora
        )
        SELECT hora,
               CASE WHEN EXTRACT(ISODOW FROM fecha) >= 6 THEN 'Fin de semana' ELSE 'Laborable' END AS tipo_dia,
               AVG(viajeros)::float8 AS viajeros
        FROM por_dia GROUP BY 1, 2 ORDER BY 2, 1""", f.pg)


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_demanda_diaria(f: Filtros) -> pd.DataFrame:
    return pg("""
        SELECT fecha, SUM(viajeros)::float8 AS viajeros,
               AVG(SUM(viajeros)) OVER (ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)::float8 AS media_7d
        FROM demanda_ruta WHERE fecha >= %(desde)s AND fecha < %(hasta)s
        GROUP BY fecha ORDER BY fecha""", f.pg)


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_top_lineas(f: Filtros, n: int = 10) -> pd.DataFrame:
    return pg("""
        WITH t AS (SELECT id_ruta, SUM(viajeros) AS viajeros FROM demanda_ruta
                   WHERE fecha >= %(desde)s AND fecha < %(hasta)s GROUP BY id_ruta)
        SELECT RANK() OVER (ORDER BY t.viajeros DESC) AS ranking, r.codigo_linea AS linea,
               r.nombre, t.viajeros::float8 AS viajeros
        FROM t JOIN rutas r ON r.id = t.id_ruta
        ORDER BY t.viajeros DESC LIMIT %(n)s""", {**f.pg, "n": n})


@st.cache_data(ttl=TTL, show_spinner=False)
def analitica(tabla: str) -> pd.DataFrame:
    """Resultado de un análisis de Spark (esquema analitica de PostgreSQL)."""
    if not tabla.isidentifier():
        raise ValueError(tabla)
    return pg(f"SELECT * FROM analitica.{tabla}")


@st.cache_data(ttl=TTL, show_spinner=False)
def pg_conteos() -> dict:
    df = pg("""SELECT (SELECT COUNT(*) FROM sensores) AS sensores,
                      (SELECT COUNT(*) FROM demanda_ruta) AS demanda,
                      (SELECT COUNT(*) FROM mediciones_diarias) AS mediciones_diarias,
                      (SELECT COUNT(*) FROM information_schema.tables
                        WHERE table_schema IN ('public', 'analitica') AND table_type = 'BASE TABLE') AS tablas""")
    return df.iloc[0].to_dict()


# ================================================================ MongoDB
def _df(filas) -> pd.DataFrame:
    return pd.DataFrame(list(filas))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_kpis(f: Filtros) -> dict:
    return mongo().kpis(**f.mongo_sensores)


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_distribucion_tipo(f: Filtros) -> pd.DataFrame:
    return _df(mongo().distribucion_por_tipo(**f.mongo_sensores))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_variacion_energia(f: Filtros) -> tuple[float | None, str]:
    """Variación (%) del consumo diario medio entre dos períodos (ver comun/periodos.py)."""
    if not f.incluye("energia"):
        return None, "El filtro de tipo de sensor excluye energía"
    periodos = periodos_a_comparar(f.desde, f.hasta + timedelta(days=1), FECHA_MIN)
    if periodos is None:
        return None, "Elige un período de al menos dos días"
    *rangos, descripcion = periodos

    def diario(ini, fin):
        kwh = mongo().consumo_total(desde=datetime.combine(ini, datetime.min.time()),
                                    hasta=datetime.combine(fin, datetime.min.time()), zona=f.mongo["zona"])
        return kwh / (fin - ini).days

    anterior, actual = (diario(*r) for r in rangos)
    return (100 * (actual / anterior - 1) if anterior else None), descripcion


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_mapa(f: Filtros, variable: str) -> pd.DataFrame:
    return _df(mongo().mapa_sensores(variable, **f.mongo))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_alertas_zona(f: Filtros, tipos: tuple[str, ...] | None = None) -> pd.DataFrame:
    """Alertas por distrito. `tipos` restringe a los de una página, dentro del filtro global."""
    if tipos is None:
        return _df(mongo().q5_alertas_por_zona(**f.mongo_sensores))
    tipos = f.seleccion(tipos)
    if not tipos:  # una lista vacía en la consulta significaría "todos"
        return pd.DataFrame()
    return _df(mongo().q5_alertas_por_zona(tipo=list(tipos), **f.mongo))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_consumo_hora(f: Filtros) -> pd.DataFrame:
    if not f.incluye("energia"):
        return pd.DataFrame()
    return _df(mongo().consumo_por_hora(**f.mongo))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_incidentes(f: Filtros) -> pd.DataFrame:
    m = f.mongo
    return _df(mongo().q8_incidentes_por_categoria(desde=m["desde"], hasta=m["hasta"]))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_eventos_tipo(f: Filtros) -> pd.DataFrame:
    return _df(mongo().q4_eventos_por_tipo(tipo_evento=list(f.eventos) or None, **f.mongo))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_eventos_criticos(f: Filtros, limite: int = 200) -> pd.DataFrame:
    from mongodb.consultas import a_local
    df = _df(mongo().q4_eventos_criticos(limite=limite, tipo_evento=list(f.eventos) or None, **f.mongo))
    if df.empty:
        return df
    df["ts"] = df["ts"].map(a_local)
    df["zona"] = df["ubicacion"].map(lambda u: (u or {}).get("zona"))
    df["detalle"] = df["payload"].map(lambda p: ", ".join(f"{k}={v}" for k, v in (p or {}).items()))
    return df[["ts", "tipo_evento", "severidad", "sensor_id", "zona", "detalle"]]


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_lecturas(f: Filtros, tipo: str | None, sensor: str | None, limite: int = 1000) -> pd.DataFrame:
    """Tabla de detalle: lecturas crudas con sus mediciones aplanadas a columnas."""
    from mongodb.consultas import a_local
    m = f.mongo
    filas = mongo().q2_lecturas_rango(m["desde"], m["hasta"], limite=limite, zona=m["zona"],
                                      tipo=tipo or list(f.tipos) or None, sensor=sensor)
    if not filas:
        return pd.DataFrame()
    base = pd.DataFrame([{"fecha_hora": a_local(d["ts"]), "sensor_id": d["sensor_id"], "tipo": d["tipo"],
                          "distrito": d.get("ubicacion", {}).get("zona")} for d in filas])
    med = pd.json_normalize([d.get("mediciones", {}) for d in filas])
    return pd.concat([base, med], axis=1)


@st.cache_data(ttl=3600, show_spinner=False)
def mg_sensores(tipo: str | None) -> list[str]:
    return mongo().sensores(tipo)


def sensores_filtrados(f: Filtros, tipo: str | None = None) -> list[str]:
    """Sensores del tipo pedido o, sin él, de los tipos elegidos en el filtro global."""
    if tipo or not f.tipos:
        return mg_sensores(tipo)
    return sorted(s for t in f.tipos for s in mg_sensores(t))


@st.cache_data(ttl=TTL, show_spinner=False)
def mg_conteos() -> dict:
    db = mongo().db
    return {c: db[c].estimated_document_count() for c in ("lecturas", "alertas", "eventos", "incidentes")}
