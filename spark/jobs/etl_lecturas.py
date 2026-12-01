"""ETL MongoDB -> HDFS (capa processed, Parquet).

Lleva al Data Lake los datos semiestructurados de los sensores IoT para analizarlos con Spark junto
al histórico de tráfico:

  lecturas    -> processed/lecturas    formato largo (sensor, hora, variable, valor), particionado por tipo/anio
  eventos     -> processed/eventos
  alertas     -> processed/alertas
  incidentes  -> processed/incidentes

`mediciones` tiene campos distintos en cada tipo de sensor. MongoDB lo convierte en pares {k, v}
($objectToArray) dentro del propio pipeline, y Spark los "explota" a una fila por variable: el
resultado tiene un esquema fijo, sin columnas nulas, que sirve para cualquier sensor nuevo.
"""
from pyspark.sql import functions as F
from pyspark.sql.types import (ArrayType, DoubleType, StringType, StructField, StructType,
                               TimestampType)

from comun import (ALERTAS, EVENTOS, INCIDENTES, LECTURAS, cronometro, crear_sesion, leer_mongo,
                   preparar_esquema_analitica)

TRABAJO = "etl_lecturas"


def a_double(expr):
    return {"$convert": {"input": expr, "to": "double", "onError": None, "onNull": None}}


UBICACION = {
    "zona_id": "$ubicacion.zona_id",
    "zona": "$ubicacion.zona",
    "area": "$ubicacion.area",
    "barrio": "$ubicacion.barrio",
    "lon": {"$arrayElemAt": ["$ubicacion.geo.coordinates", 0]},
    "lat": {"$arrayElemAt": ["$ubicacion.geo.coordinates", 1]},
}
CAMPOS_UBICACION = [StructField(c, StringType()) for c in ("zona_id", "zona", "area", "barrio")] + [
    StructField("lon", DoubleType()), StructField("lat", DoubleType())]


def s(*campos):
    return StructType(list(campos))


def lecturas(spark):
    pipeline = [{"$project": {
        "_id": 0, "sensor_id": 1, "tipo": 1, "ts": 1, **UBICACION,
        "med": {"$map": {"input": {"$objectToArray": "$mediciones"}, "as": "m",
                         "in": {"k": "$$m.k", "v": a_double("$$m.v")}}},
    }}]
    esquema = s(StructField("sensor_id", StringType()), StructField("tipo", StringType()),
                StructField("ts", TimestampType()), *CAMPOS_UBICACION,
                StructField("med", ArrayType(s(StructField("k", StringType()),
                                               StructField("v", DoubleType())))))
    docs = leer_mongo(spark, "lecturas", pipeline, esquema)

    largo = (docs
             .select("sensor_id", "tipo", "ts", "zona_id", "zona", "area", "barrio", "lon", "lat",
                     F.explode("med").alias("m"))
             .select("*", F.col("m.k").alias("variable"), F.col("m.v").alias("valor"))
             .drop("m")
             .where(F.col("valor").isNotNull() & ~F.isnan("valor"))
             # La sesión usa Europe/Madrid: fecha y hora quedan en hora local.
             .withColumn("fecha", F.to_date("ts"))
             .withColumn("anio", F.year("ts"))
             .withColumn("mes", F.month("ts"))
             .withColumn("hora", F.hour("ts")))

    with cronometro(spark, TRABAJO, "lecturas", "MongoDB lecturas -> HDFS Parquet (largo)") as r:
        (largo.repartition("tipo", "anio")
              .write.mode("overwrite").partitionBy("tipo", "anio").parquet(LECTURAS))
        r["filas"] = spark.read.parquet(LECTURAS).count()
    print(f"[lecturas] {r['filas']} observaciones (sensor-hora-variable) en {LECTURAS}")


def eventos(spark):
    pipeline = [{"$project": {"_id": 0, "sensor_id": 1, "ts": 1, "tipo_evento": 1, "severidad": 1,
                              **UBICACION}}]
    esquema = s(StructField("sensor_id", StringType()), StructField("ts", TimestampType()),
                StructField("tipo_evento", StringType()), StructField("severidad", StringType()),
                *CAMPOS_UBICACION)
    with cronometro(spark, TRABAJO, "eventos") as r:
        df = leer_mongo(spark, "eventos", pipeline, esquema).withColumn("fecha", F.to_date("ts"))
        df.write.mode("overwrite").parquet(EVENTOS)
        r["filas"] = spark.read.parquet(EVENTOS).count()
    print(f"[eventos] {r['filas']} filas")


def alertas(spark):
    pipeline = [{"$project": {"_id": 0, "sensor_id": 1, "tipo_sensor": 1, "ts": 1, "variable": 1,
                              "valor": a_double("$valor"), "umbral": a_double("$umbral"),
                              "unidad": 1, "nivel": 1, "estado": 1, **UBICACION}}]
    esquema = s(StructField("sensor_id", StringType()), StructField("tipo_sensor", StringType()),
                StructField("ts", TimestampType()), StructField("variable", StringType()),
                StructField("valor", DoubleType()), StructField("umbral", DoubleType()),
                StructField("unidad", StringType()), StructField("nivel", StringType()),
                StructField("estado", StringType()), *CAMPOS_UBICACION)
    with cronometro(spark, TRABAJO, "alertas") as r:
        df = leer_mongo(spark, "alertas", pipeline, esquema).withColumn("fecha", F.to_date("ts"))
        df.write.mode("overwrite").parquet(ALERTAS)
        r["filas"] = spark.read.parquet(ALERTAS).count()
    print(f"[alertas] {r['filas']} filas")


def incidentes(spark):
    pipeline = [{"$project": {"_id": 0, "categoria": 1, "ts": 1, "estado": 1, "prioridad": 1,
                              "via": "$ubicacion.via"}}]
    esquema = s(StructField("categoria", StringType()), StructField("ts", TimestampType()),
                StructField("estado", StringType()), StructField("prioridad", StringType()),
                StructField("via", StringType()))
    with cronometro(spark, TRABAJO, "incidentes") as r:
        df = leer_mongo(spark, "incidentes", pipeline, esquema).withColumn("fecha", F.to_date("ts"))
        df.write.mode("overwrite").parquet(INCIDENTES)
        r["filas"] = spark.read.parquet(INCIDENTES).count()
    print(f"[incidentes] {r['filas']} filas")


def main():
    spark = crear_sesion(TRABAJO)
    preparar_esquema_analitica(spark)
    lecturas(spark)
    eventos(spark)
    alertas(spark)
    incidentes(spark)
    spark.stop()


if __name__ == "__main__":
    main()
