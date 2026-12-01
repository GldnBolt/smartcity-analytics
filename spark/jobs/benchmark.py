"""Comparación experimental, parte Spark: las mismas preguntas de comparacion/benchmark.py.

  E1  Consulta puntual    NO2 medio del sensor AIR-008 el 15/01/2025      (Parquet, poda tipo/anio)
  E2  Agregación global   promedio de cada variable IoT                   (Parquet, 8,8 M observaciones)
  E3  Escaneo masivo      intensidad media mensual del histórico          (CSV de 15 min y Parquet por hora)

Se mide solo la consulta (la sesión de Spark y la reserva de executors en YARN ya están creadas),
con un calentamiento y REPETICIONES ejecuciones; la lectura del CSV se mide una vez.
"""
import os
import statistics
import time

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from comun import (LANDING_TRAFICO, LECTURAS, TRAFICO_PUNTO_HORA, crear_sesion, pg_ejecutar, tiene_datos)

REPETICIONES = int(os.environ.get("REPETICIONES", "3"))
DDL = """CREATE TABLE IF NOT EXISTS analitica.benchmark (
    experimento TEXT NOT NULL, tecnologia TEXT NOT NULL, variante TEXT NOT NULL,
    repeticion INT NOT NULL, segundos NUMERIC(12,4), filas BIGINT, resultado TEXT,
    ejecutado TIMESTAMPTZ NOT NULL DEFAULT now())"""


def sql_texto(v):
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"


def medir(spark, experimento, variante, fn, repeticiones=REPETICIONES, calentar=True):
    if calentar:
        fn()
    medidas = []
    for i in range(1, repeticiones + 1):
        t0 = time.perf_counter()
        filas, resultado = fn()
        medidas.append((i, time.perf_counter() - t0, filas, resultado))
    print(f"  {experimento} {variante:<48} mediana {statistics.median(m[1] for m in medidas) * 1000:10.1f} ms"
          f"   -> {medidas[0][3]}")
    sentencias = [f"DELETE FROM analitica.benchmark WHERE experimento = '{experimento}' "
                  f"AND tecnologia = 'Spark' AND variante = {sql_texto(variante)}"]
    for rep, seg, filas, res in medidas:
        sentencias.append("INSERT INTO analitica.benchmark (experimento, tecnologia, variante, repeticion, "
                          f"segundos, filas, resultado) VALUES ('{experimento}', 'Spark', {sql_texto(variante)}, "
                          f"{rep}, {seg:.4f}, {filas}, {sql_texto(res)})")
    pg_ejecutar(spark, *sentencias)


def main():
    spark = crear_sesion("benchmark")
    pg_ejecutar(spark, "CREATE SCHEMA IF NOT EXISTS analitica", DDL)
    lecturas = spark.read.parquet(LECTURAS)

    def e1():
        r = (lecturas.where((F.col("tipo") == "calidad_aire") & (F.col("anio") == 2025)
                            & (F.col("sensor_id") == "AIR-008") & (F.col("fecha") == F.lit("2025-01-15").cast("date"))
                            & (F.col("variable") == "no2"))
             .agg(F.avg("valor")).collect())
        return len(r), f"{r[0][0]:.3f}" if r and r[0][0] is not None else "sin dato"

    def e2():
        r = lecturas.groupBy("tipo", "variable").agg(F.avg("valor").alias("v")).collect()
        no2 = next((x.v for x in r if x.tipo == "calidad_aire" and x.variable == "no2"), None)
        return len(r), f"{len(r)} variables; NO2 = {no2:.3f}" if no2 is not None else f"{len(r)} variables"

    def e3_csv():
        esquema = StructType([StructField(c, StringType()) for c in
                              ("id", "fecha", "tipo_elem", "intensidad", "ocupacion", "carga", "vmed", "error",
                               "periodo_integracion")])
        csv = (spark.read.option("header", True).option("sep", ";").option("quote", '"')
               .option("encoding", "ISO-8859-1").schema(esquema).csv(LANDING_TRAFICO))
        v = F.col("intensidad").cast("double")
        r = sorted(csv.groupBy("anio", "mes").agg(F.avg(F.when(v >= 0, v))).collect())
        return len(r), f"{len(r)} meses; {r[0][0]}-{r[0][1]:02d} = {r[0][2]:.2f}" if r else "sin datos"

    def e3_parquet():
        h = spark.read.parquet(TRAFICO_PUNTO_HORA)
        # Media ponderada por registros de las medias horarias: aproxima la media de 15 minutos.
        r = sorted(h.groupBy("anio", "mes")
                   .agg((F.sum(F.col("intensidad_media") * F.col("registros"))
                         / F.sum(F.when(F.col("intensidad_media").isNotNull(), F.col("registros")))).alias("v"))
                   .collect())
        return len(r), f"{len(r)} meses; {r[0][0]}-{r[0][1]:02d} = {r[0][2]:.2f}" if r else "sin datos"

    print("Spark")
    medir(spark, "E1", "Parquet con poda de particiones", e1)
    medir(spark, "E2", "Parquet (8,8 M observaciones)", e2)
    if tiene_datos(spark, LANDING_TRAFICO):
        medir(spark, "E3", "CSV de 15 minutos", e3_csv, repeticiones=1, calentar=False)
    if tiene_datos(spark, TRAFICO_PUNTO_HORA):
        medir(spark, "E3", "Parquet agregado por hora (capa processed)", e3_parquet)
    spark.stop()


if __name__ == "__main__":
    main()
