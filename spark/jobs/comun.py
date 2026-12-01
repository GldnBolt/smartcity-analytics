"""Utilidades compartidas por los trabajos PySpark de SmartCity.

Regla del módulo: solo DataFrames y Spark SQL, sin UDF de Python. Así todo el cálculo se ejecuta
en la JVM de los executors de YARN (más rápido, y los NodeManagers no necesitan Python).
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

# --- Data Lake en HDFS -------------------------------------------------------------------------
HDFS = "hdfs://namenode:9000/smartcity"
LANDING_TRAFICO = f"{HDFS}/landing/trafico_csv"
PUNTOS_TRAFICO_CSV = f"{HDFS}/raw/trafico_zip/puntos_trafico_2025.csv"
PROCESSED = f"{HDFS}/processed"
ANALYTICS = f"{HDFS}/analytics"

LECTURAS = f"{PROCESSED}/lecturas"                    # formato largo: una fila por sensor, hora y variable
EVENTOS = f"{PROCESSED}/eventos"
ALERTAS = f"{PROCESSED}/alertas"
INCIDENTES = f"{PROCESSED}/incidentes"
TRAFICO_PUNTO_HORA = f"{PROCESSED}/trafico_punto_hora"  # histórico completo agregado por punto y hora
PUNTOS_TRAFICO = f"{PROCESSED}/puntos_trafico"

# --- Conexiones ----------------------------------------------------------------------------------
PG_URL = os.environ.get("PG_URL", "jdbc:postgresql://postgres:5432/smartcity")
PG_PROPS = {
    "user": os.environ.get("PG_USER", "smartcity"),
    "password": os.environ.get("PG_PASSWORD", "smartcity"),
    "driver": "org.postgresql.Driver",
}
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://mongo:27017")
MONGO_DB = os.environ.get("MONGO_DB", "smartcity")
ESQUEMA_ANALITICA = "analitica"


def crear_sesion(nombre: str) -> SparkSession:
    spark = SparkSession.builder.appName(f"smartcity-{nombre}").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


# --- HDFS ----------------------------------------------------------------------------------------
def existe(spark: SparkSession, ruta: str) -> bool:
    jvm = spark.sparkContext._jvm
    p = jvm.org.apache.hadoop.fs.Path(ruta)
    return p.getFileSystem(spark.sparkContext._jsc.hadoopConfiguration()).exists(p)


def tiene_datos(spark: SparkSession, ruta: str) -> bool:
    """La carpeta existe y contiene algo (init-hdfs.sh crea las carpetas vacías)."""
    if not existe(spark, ruta):
        return False
    jvm = spark.sparkContext._jvm
    p = jvm.org.apache.hadoop.fs.Path(ruta)
    fs = p.getFileSystem(spark.sparkContext._jsc.hadoopConfiguration())
    return len(fs.listStatus(p)) > 0


def tabla_local(spark: SparkSession, filas: list, columnas: list) -> DataFrame:
    """DataFrame pequeño a partir de valores de Python, sin Python en los executors.

    spark.createDataFrame(lista) serializa las filas con pickle y obliga a los executors a lanzar
    un proceso de Python para leerlas. Aquí las filas se convierten en literales de Spark SQL
    (un array de structs que `inline` despliega), que se evalúan dentro de la JVM.
    columnas: [(nombre, tipo SQL)], p. ej. [("indicador", "string"), ("pearson", "double")]
    """
    structs = [F.struct(*[F.lit(v).cast(t).alias(c) for v, (c, t) in zip(fila, columnas)])
               for fila in filas]
    return spark.range(1).select(F.inline(F.array(*structs)))


# --- MongoDB -------------------------------------------------------------------------------------
def leer_mongo(spark: SparkSession, coleccion: str, pipeline: list, schema) -> DataFrame:
    """Lee una colección aplicando un pipeline de agregación en MongoDB (pushdown).

    El esquema explícito evita que el conector lo infiera por muestreo: `mediciones` tiene campos
    distintos en cada tipo de sensor y una muestra podría no verlos todos.
    """
    return (spark.read.format("mongodb")
            .option("connection.uri", MONGO_URI)
            .option("database", MONGO_DB)
            .option("collection", coleccion)
            .option("aggregation.pipeline", json.dumps(pipeline))
            # Particiones de 16 MB (por defecto 64): cada tarea retiene menos documentos BSON en
            # memoria, necesario con executors pequeños (512 MB) y 2 tareas por executor.
            .option("partitioner.options.partition.size", "16")
            .schema(schema)
            .load())


# --- PostgreSQL ----------------------------------------------------------------------------------
def leer_pg(spark: SparkSession, tabla_o_consulta: str) -> DataFrame:
    """Lee una tabla o una consulta (entre paréntesis con alias) de PostgreSQL por JDBC."""
    return spark.read.jdbc(PG_URL, tabla_o_consulta, properties=PG_PROPS)


def pg_ejecutar(spark: SparkSession, *sentencias: str) -> None:
    """Ejecuta DDL/DML en PostgreSQL desde el driver (java.sql por py4j, mismo driver JDBC)."""
    jvm = spark.sparkContext._jvm
    conn = jvm.java.sql.DriverManager.getConnection(PG_URL, PG_PROPS["user"], PG_PROPS["password"])
    try:
        st = conn.createStatement()
        for s in sentencias:
            st.execute(s)
    finally:
        conn.close()


def escribir_pg(df: DataFrame, tabla: str, modo: str = "overwrite", conexiones: int = 1) -> None:
    """Escribe por JDBC con pocas conexiones simultáneas: cada partición abre una conexión, y
    con decenas a la vez PostgreSQL (y el DNS de Docker bajo carga) se saturan sin ganar nada."""
    (df.coalesce(conexiones).write.mode(modo)
       .option("batchsize", 10000)
       .jdbc(PG_URL + "?reWriteBatchedInserts=true", tabla, properties=PG_PROPS))


def publicar(spark: SparkSession, df: DataFrame, nombre: str, mostrar: int = 10) -> int:
    """Guarda un resultado analítico en HDFS (/smartcity/analytics/<nombre>, Parquet) y en
    PostgreSQL (analitica.<nombre>) para el dashboard. Devuelve el número de filas."""
    df = df.cache()
    filas = df.count()
    df.write.mode("overwrite").parquet(f"{ANALYTICS}/{nombre}")
    escribir_pg(df, f"{ESQUEMA_ANALITICA}.{nombre}")
    print(f"\n--- {nombre}: {filas} filas -> HDFS {ANALYTICS}/{nombre} y PostgreSQL {ESQUEMA_ANALITICA}.{nombre}")
    if mostrar:
        df.show(mostrar, truncate=False)
    df.unpersist()
    return filas


def preparar_esquema_analitica(spark: SparkSession) -> None:
    pg_ejecutar(spark,
        f"CREATE SCHEMA IF NOT EXISTS {ESQUEMA_ANALITICA}",
        f"""CREATE TABLE IF NOT EXISTS {ESQUEMA_ANALITICA}.ejecuciones (
               trabajo TEXT NOT NULL, paso TEXT NOT NULL, inicio TIMESTAMPTZ NOT NULL,
               segundos NUMERIC(10,2) NOT NULL, filas BIGINT, detalle TEXT)""")


@contextmanager
def cronometro(spark: SparkSession, trabajo: str, paso: str, detalle: str = ""):
    """Mide un paso y lo registra en analitica.ejecuciones (evidencia para la comparación
    experimental entre tecnologías). El bloque puede fijar `r["filas"]`."""
    r = {"filas": None}
    inicio = time.time()
    yield r
    seg = time.time() - inicio
    print(f"[tiempo] {trabajo}/{paso}: {seg:.1f} s")
    filas = "NULL" if r["filas"] is None else int(r["filas"])
    det = detalle.replace("'", "''")
    pg_ejecutar(spark,
        f"INSERT INTO {ESQUEMA_ANALITICA}.ejecuciones VALUES ('{trabajo}', '{paso}', "
        f"to_timestamp({inicio}), {seg:.2f}, {filas}, '{det}')")
