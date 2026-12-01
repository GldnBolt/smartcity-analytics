"""Comparación experimental: la misma pregunta en PostgreSQL, MongoDB y Hive (Spark en
spark/jobs/benchmark.py) y el almacenamiento que ocupa cada tecnología.

    docker compose --profile dashboard run --rm dashboard python -m comparacion.benchmark

Experimentos (los mismos en las cuatro tecnologías):
  E1  Consulta puntual    NO2 medio del sensor AIR-008 el 15/01/2025 (hora local de Madrid)
  E2  Agregación global   promedio de cada variable sobre todas las observaciones IoT
  E3  Escaneo masivo      intensidad media mensual del histórico de tráfico de 15 minutos

Método: una ejecución de calentamiento (no se registra) y REPETICIONES ejecuciones medidas; se
reporta la mediana. Las consultas que tardan minutos (Hive sobre CSV) se miden una sola vez.
Cada ejecución guarda su resultado para comprobar que todas las tecnologías responden lo mismo.
Resultados: PostgreSQL analitica.benchmark y analitica.almacenamiento.
"""
from __future__ import annotations

import os
import statistics
import time
from datetime import datetime, timezone

import psycopg
import requests
from pymongo import MongoClient

PG_DSN = os.getenv("PG_DSN", "postgresql://smartcity:smartcity@localhost:5432/smartcity")
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
HIVE_HOST = os.getenv("HIVE_HOST", "localhost")
HDFS_HTTP = os.getenv("HDFS_HTTP", "http://localhost:9870")
REPETICIONES = int(os.getenv("REPETICIONES", "3"))

SENSOR, FECHA = "AIR-008", "2025-01-15"
# 15/01/2025 en Madrid (UTC+1 en invierno) -> intervalo UTC, como se guarda `ts` en MongoDB.
DIA_UTC = (datetime(2025, 1, 14, 23, tzinfo=timezone.utc), datetime(2025, 1, 15, 23, tzinfo=timezone.utc))

NO_APLICA = {
    ("E3", "PostgreSQL"): "No guarda el histórico de 15 minutos (314 M filas, 17,4 GB): solo resúmenes diarios. "
                          "Cargarlo exigiría índices y almacenamiento de varias veces su tamaño para un dato "
                          "que solo se lee en lote.",
    ("E3", "MongoDB"): "Solo guarda 63 puntos de tráfico seleccionados (57 con lecturas), agregados por hora (~1 % del histórico): "
                       "los documentos y sus índices multiplicarían el tamaño sin aportar consultas puntuales.",
}

DDL = """
CREATE SCHEMA IF NOT EXISTS analitica;
CREATE TABLE IF NOT EXISTS analitica.benchmark (
    experimento TEXT NOT NULL, tecnologia TEXT NOT NULL, variante TEXT NOT NULL,
    repeticion INT NOT NULL, segundos NUMERIC(12,4), filas BIGINT, resultado TEXT,
    ejecutado TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS analitica.almacenamiento (
    tecnologia TEXT NOT NULL, objeto TEXT NOT NULL, descripcion TEXT, registros BIGINT,
    bytes_datos BIGINT, bytes_indices BIGINT, bytes_total BIGINT,
    medido TIMESTAMPTZ NOT NULL DEFAULT now());
"""


# ------------------------------------------------------------------ medición
def medir(nombre, fn, repeticiones=REPETICIONES, calentar=True):
    """Ejecuta fn() (que devuelve (filas, resultado)) y devuelve las mediciones."""
    if calentar:
        fn()
    medidas = []
    for i in range(1, repeticiones + 1):
        t0 = time.perf_counter()
        filas, resultado = fn()
        seg = time.perf_counter() - t0
        medidas.append((i, seg, filas, resultado))
    med = statistics.median(m[1] for m in medidas)
    print(f"  {nombre:<46} mediana {med * 1000:10.1f} ms   filas={medidas[0][2]:<4} -> {medidas[0][3]}")
    return medidas


def guardar(pg, experimento, tecnologia, variante, medidas):
    with pg.cursor() as cur:
        cur.execute("DELETE FROM analitica.benchmark WHERE experimento = %s AND tecnologia = %s AND variante = %s",
                    (experimento, tecnologia, variante))
        for rep, seg, filas, res in medidas:
            cur.execute("INSERT INTO analitica.benchmark (experimento, tecnologia, variante, repeticion, segundos, "
                        "filas, resultado) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (experimento, tecnologia, variante, rep, seg, filas, res))


def no_aplica(pg, experimento, tecnologia):
    motivo = NO_APLICA[(experimento, tecnologia)]
    guardar(pg, experimento, tecnologia, "no aplica", [(0, None, None, motivo)])
    print(f"  {tecnologia:<46} no aplica")


def resumen_e2(filas):
    """Resultado comparable de E2: número de variables y promedio de NO2."""
    no2 = next((v for t, var, v in filas if t == "calidad_aire" and var == "no2"), None)
    return len(filas), f"{len(filas)} variables; NO2 = {no2:.3f}" if no2 is not None else f"{len(filas)} variables"


# ------------------------------------------------------------------ PostgreSQL
def postgres(pg):
    print("PostgreSQL")

    def e1():
        with pg.cursor() as cur:
            cur.execute("""SELECT m.promedio::float8 FROM mediciones_diarias m
                           JOIN sensores s USING (id_sensor) JOIN variables v ON v.id = m.id_variable
                           WHERE s.codigo = %s AND v.tipo_sensor = 'calidad_aire' AND v.codigo = 'no2'
                             AND m.fecha = %s""", (SENSOR, FECHA))
            r = cur.fetchall()
        return len(r), f"{r[0][0]:.3f}" if r else "sin dato"

    def e2():
        with pg.cursor() as cur:
            # El promedio global se reconstruye exacto desde los resúmenes diarios: sum(promedio*n)/sum(n).
            cur.execute("""SELECT v.tipo_sensor, v.codigo,
                                  (SUM(m.promedio * m.n_lecturas) / SUM(m.n_lecturas))::float8
                           FROM mediciones_diarias m JOIN variables v ON v.id = m.id_variable
                           GROUP BY v.tipo_sensor, v.codigo""")
            return resumen_e2(cur.fetchall())

    guardar(pg, "E1", "PostgreSQL", "índice de la PK (mediciones_diarias)", medir("E1 índice PK", e1))
    guardar(pg, "E2", "PostgreSQL", "resúmenes diarios preagregados (572 mil filas)", medir("E2 resúmenes diarios", e2))
    no_aplica(pg, "E3", "PostgreSQL")


# ------------------------------------------------------------------ MongoDB
def mongodb(pg):
    print("MongoDB")
    db = MongoClient(MONGO_URI).smartcity

    def e1():
        r = list(db.lecturas.aggregate([
            {"$match": {"sensor_id": SENSOR, "ts": {"$gte": DIA_UTC[0].replace(tzinfo=None),
                                                     "$lt": DIA_UTC[1].replace(tzinfo=None)}}},
            {"$group": {"_id": None, "no2": {"$avg": "$mediciones.no2"}}}]))
        return len(r), f"{r[0]['no2']:.3f}" if r and r[0]["no2"] is not None else "sin dato"

    def e2():
        r = db.lecturas.aggregate([
            {"$project": {"tipo": 1, "m": {"$objectToArray": "$mediciones"}}},
            {"$unwind": "$m"},
            {"$match": {"m.v": {"$type": "number"}}},
            {"$group": {"_id": {"t": "$tipo", "k": "$m.k"}, "v": {"$avg": "$m.v"}}}], allowDiskUse=True)
        return resumen_e2([(d["_id"]["t"], d["_id"]["k"], d["v"]) for d in r])

    guardar(pg, "E1", "MongoDB", "índice {sensor_id, ts}", medir("E1 índice compuesto", e1))
    guardar(pg, "E2", "MongoDB", "pipeline sobre 2,1 M documentos", medir("E2 $objectToArray + $group", e2))
    no_aplica(pg, "E3", "MongoDB")


# ------------------------------------------------------------------ Hive
def hive(pg):
    print("Hive")
    try:
        from pyhive import hive as pyhive
        conn = pyhive.connect(host=HIVE_HOST, port=10000, username="hive", database="smartcity")
    except Exception as e:  # noqa: BLE001
        print(f"  Hive no disponible ({e}); se omite. Levántalo con .\\hadoop.ps1 up")
        return
    cur = conn.cursor()

    def consulta(sql):
        def fn():
            cur.execute(sql)
            return cur.fetchall()
        return fn

    def e1():
        r = consulta(f"""SELECT AVG(valor) FROM lecturas_iot
                         WHERE tipo = 'calidad_aire' AND anio = 2025 AND sensor_id = '{SENSOR}'
                           AND fecha = DATE '{FECHA}' AND variable = 'no2'""")()
        return len(r), f"{r[0][0]:.3f}" if r and r[0][0] is not None else "sin dato"

    def e2():
        return resumen_e2(consulta("SELECT tipo, variable, AVG(valor) FROM lecturas_iot GROUP BY tipo, variable")())

    def e3():
        r = consulta("""SELECT anio, mes,
                               AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END)
                        FROM trafico_historico GROUP BY anio, mes""")()
        r = sorted(r)
        return len(r), f"{len(r)} meses; {r[0][0]}-{r[0][1]:02d} = {r[0][2]:.2f}" if r else "sin datos"

    guardar(pg, "E1", "Hive", "Parquet con poda de particiones", medir("E1 Parquet (poda tipo/anio)", e1))
    guardar(pg, "E2", "Hive", "Parquet (8,8 M observaciones)", medir("E2 Parquet", e2))
    guardar(pg, "E3", "Hive", "CSV de 15 minutos (Tez local)",
            medir("E3 CSV histórico (1 ejecución)", e3, repeticiones=1, calentar=False))
    conn.close()


# ------------------------------------------------------------------ almacenamiento
def almacenamiento(pg):
    print("Almacenamiento")
    filas = []
    with pg.cursor() as cur:
        for tabla, desc in (("mediciones_diarias", "Resúmenes diarios (Spark)"),
                            ("demanda_ruta", "Viajeros EMT por línea y hora"),
                            ("sensores", "Maestro de sensores")):
            # Tabla y sus particiones (pg_partition_tree no devuelve nada si no está particionada).
            cur.execute("""SELECT SUM(pg_table_size(r)), SUM(pg_indexes_size(r)), SUM(pg_total_relation_size(r))
                           FROM (SELECT relid AS r FROM pg_partition_tree(%(t)s::regclass)
                                 UNION SELECT %(t)s::regclass) x""", {"t": tabla})
            datos, idx, total = cur.fetchone()
            cur.execute(f"SELECT COUNT(*) FROM {tabla}")
            filas.append(("PostgreSQL", tabla, desc, cur.fetchone()[0], datos, idx, total))
    db = MongoClient(MONGO_URI).smartcity
    for col, desc in (("lecturas", "Lecturas IoT (documentos)"), ("alertas", "Alertas"), ("eventos", "Eventos")):
        s = db.command("collStats", col)
        filas.append(("MongoDB", col, desc, s["count"], s["storageSize"], s["totalIndexSize"],
                      s["storageSize"] + s["totalIndexSize"]))
    try:
        for ruta, desc in (("/smartcity/landing/trafico_csv", "Histórico de tráfico en CSV (15 min)"),
                           ("/smartcity/processed/trafico_punto_hora", "Histórico agregado por hora (Parquet)"),
                           ("/smartcity/processed/lecturas", "Lecturas IoT en formato largo (Parquet)"),
                           ("/smartcity/raw", "Archivos originales (ZIP/CSV)")):
            r = requests.get(f"{HDFS_HTTP}/webhdfs/v1{ruta}?op=GETCONTENTSUMMARY", timeout=10).json()["ContentSummary"]
            # bytes_datos = tamaño lógico; bytes_total = con las 2 réplicas de HDFS
            filas.append(("HDFS", ruta, desc, r["fileCount"], r["length"], 0, r["spaceConsumed"]))
    except requests.RequestException as e:
        print(f"  HDFS no disponible ({e}); se omite")
    with pg.cursor() as cur:
        cur.execute("DELETE FROM analitica.almacenamiento")
        cur.executemany("INSERT INTO analitica.almacenamiento (tecnologia, objeto, descripcion, registros, "
                        "bytes_datos, bytes_indices, bytes_total) VALUES (%s, %s, %s, %s, %s, %s, %s)", filas)
    for f in filas:
        print(f"  {f[0]:<11} {f[1]:<42} {float(f[6]) / 1e6:10.1f} MB")


def main():
    with psycopg.connect(PG_DSN, autocommit=True) as pg:
        pg.execute(DDL)
        postgres(pg)
        mongodb(pg)
        hive(pg)
        almacenamiento(pg)
    print("\nResultados en analitica.benchmark y analitica.almacenamiento. "
          "Para Spark: .\\hadoop.ps1 spark -Job benchmark")


if __name__ == "__main__":
    main()
