"""Conexiones a las cuatro tecnologías del proyecto.

  PostgreSQL  psycopg          maestros, transporte EMT, mediciones_diarias y resultados de Spark (analitica.*)
  MongoDB     pymongo          lecturas IoT, alertas, eventos, incidentes (mongodb/consultas.py)
  Hadoop      WebHDFS / JMX    estado del clúster HDFS y de YARN (aplicaciones Spark ejecutadas)
  Hive        PyHive (Thrift)  consultas SQL sobre el histórico de tráfico en HDFS

Cada función devuelve un DataFrame. Los errores de conexión se propagan como `ErrorFuente` para
que cada página muestre un aviso claro en lugar de romperse (Hadoop y Hive son opcionales: el
clúster puede estar apagado).
"""
from __future__ import annotations

import os
import time

import pandas as pd
import requests
import streamlit as st

PG_DSN = os.getenv("PG_DSN", "postgresql://smartcity:smartcity@localhost:5432/smartcity")
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
HDFS_HTTP = os.getenv("HDFS_HTTP", "http://localhost:9870")
YARN_HTTP = os.getenv("YARN_HTTP", "http://localhost:8088")
HIVE_HOST = os.getenv("HIVE_HOST", "localhost")
HIVE_PORT = int(os.getenv("HIVE_PORT", "10000"))


class ErrorFuente(RuntimeError):
    """Una fuente de datos no está disponible."""


# --- PostgreSQL ----------------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def _pg_conexion():
    import psycopg
    return psycopg.connect(PG_DSN, autocommit=True, connect_timeout=5)


def pg(sql: str, params: dict | tuple | None = None) -> pd.DataFrame:
    """Ejecuta una consulta parametrizada en PostgreSQL y devuelve un DataFrame."""
    import psycopg
    try:
        conn = _pg_conexion()
        if conn.closed:
            _pg_conexion.clear()
            conn = _pg_conexion()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [c.name for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
    except psycopg.OperationalError as e:
        _pg_conexion.clear()
        raise ErrorFuente(f"PostgreSQL no responde: {e}") from e
    except psycopg.errors.UndefinedTable as e:
        raise ErrorFuente(f"Falta una tabla en PostgreSQL ({e.diag.message_primary}). "
                          "¿Se ejecutó el pipeline de Spark?") from e


# --- MongoDB -------------------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def mongo():
    """Consultas parametrizadas de MongoDB (mongodb/consultas.py, las mismas de los scripts)."""
    from mongodb.consultas import ConsultasMongo
    q = ConsultasMongo(MONGO_URI)
    q.db.client.admin.command("ping")
    return q


# --- Hadoop (REST) -------------------------------------------------------------------------------
def _rest(url: str) -> dict:
    try:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        raise ErrorFuente(f"El clúster Hadoop no responde ({url.split('/')[2]}). "
                          "Levántalo con .\\hadoop.ps1 up") from e


def hdfs_jmx(bean: str) -> dict:
    datos = _rest(f"{HDFS_HTTP}/jmx?qry=Hadoop:service=NameNode,name={bean}")["beans"]
    return datos[0] if datos else {}


def hdfs_resumen(ruta: str) -> dict:
    return _rest(f"{HDFS_HTTP}/webhdfs/v1{ruta}?op=GETCONTENTSUMMARY")["ContentSummary"]


def hdfs_listar(ruta: str) -> list[dict]:
    return _rest(f"{HDFS_HTTP}/webhdfs/v1{ruta}?op=LISTSTATUS")["FileStatuses"]["FileStatus"]


def yarn(ruta: str) -> dict:
    return _rest(f"{YARN_HTTP}/ws/v1/cluster/{ruta}")


# --- Hive ----------------------------------------------------------------------------------------
def hive(sql: str) -> tuple[pd.DataFrame, float]:
    """Ejecuta una consulta en HiveServer2. Devuelve (resultado, segundos)."""
    from pyhive import hive as pyhive
    t0 = time.time()
    try:
        conn = pyhive.connect(host=HIVE_HOST, port=HIVE_PORT, username="hive", database="smartcity")
    except Exception as e:  # Thrift no tiene una jerarquía de errores de red uniforme
        raise ErrorFuente(f"HiveServer2 no responde en {HIVE_HOST}:{HIVE_PORT}: {e}") from e
    try:
        cur = conn.cursor()
        cur.execute(sql)
        cols = [c[0].split(".")[-1] for c in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        conn.close()
    return df, time.time() - t0
