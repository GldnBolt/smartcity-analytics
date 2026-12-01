"""ETL del histórico de tráfico en HDFS: CSV de 15 minutos (landing) -> Parquet por punto y hora.

Entrada:  /smartcity/landing/trafico_csv/anio=AAAA/mes=MM/*.csv   (314 M filas, 17,4 GB, todos los
          puntos de medida de Madrid, la misma que consulta Hive)
Salida:   /smartcity/processed/trafico_punto_hora   (particionado por anio/mes, ~4x menos filas,
          columnar y comprimido: los análisis lo leen en segundos en lugar de volver a leer el CSV)
          /smartcity/processed/puntos_trafico       (catálogo de puntos con distrito y coordenadas)

Uso: etl_trafico.py [--desde AAAA-MM] [--hasta AAAA-MM]
     Solo procesa esos meses (poda de particiones) y reemplaza únicamente esas particiones.
"""
import argparse

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from comun import (LANDING_TRAFICO, PUNTOS_TRAFICO, PUNTOS_TRAFICO_CSV, TRAFICO_PUNTO_HORA,
                   cronometro, crear_sesion, existe, preparar_esquema_analitica, tiene_datos)

TRABAJO = "etl_trafico"
COLUMNAS = ["id", "fecha", "tipo_elem", "intensidad", "ocupacion", "carga", "vmed", "error",
            "periodo_integracion"]


def aaaamm(texto):
    a, m = texto.split("-")
    return int(a) * 100 + int(m)


def medida(col, minimo_exclusivo=None):
    """Convierte a número; -1 (y vmed = 0) significa 'sin dato' en la fuente.
    Ojo: en Spark NaN es mayor que cualquier número (NaN > 0 es verdadero), por eso se excluye aparte."""
    v = F.col(col).cast("double")
    valido = v > minimo_exclusivo if minimo_exclusivo is not None else v >= 0
    return F.when(valido & ~F.isnan(v), v)


def historico(spark, desde, hasta):
    esquema = StructType([StructField(c, StringType()) for c in COLUMNAS])
    crudo = (spark.read
             .option("header", True).option("sep", ";").option("quote", '"')
             .option("encoding", "ISO-8859-1")
             .schema(esquema)
             .csv(LANDING_TRAFICO))          # anio y mes se descubren de las carpetas (particiones)

    periodo = F.col("anio") * 100 + F.col("mes")
    if desde:
        crudo = crudo.where(periodo >= aaaamm(desde))   # filtro sobre particiones: poda de carpetas
    if hasta:
        crudo = crudo.where(periodo <= aaaamm(hasta))

    limpio = (crudo
              .withColumn("ts", F.to_timestamp("fecha", "yyyy-MM-dd HH:mm:ss"))
              .where(F.col("ts").isNotNull() & F.col("id").isNotNull())
              # La M-30 aparece como "M30" y como "C30" (Calle 30) según el mes.
              .withColumn("tipo_via", F.when(F.col("tipo_elem").isin("M30", "C30"), "M30")
                                       .otherwise(F.col("tipo_elem")))
              .withColumn("intensidad", medida("intensidad"))
              .withColumn("ocupacion", medida("ocupacion"))
              .withColumn("carga", medida("carga"))
              .withColumn("vmed", medida("vmed", 0))
              .withColumn("con_error", (F.coalesce(F.col("error"), F.lit("")) != "N").cast("int")))

    por_hora = (limpio
                .groupBy("anio", "mes", "id", "tipo_via",
                         F.to_date("ts").alias("fecha"), F.hour("ts").alias("hora"))
                .agg(F.count("*").alias("registros"),
                     F.sum("con_error").alias("registros_error"),
                     F.round(F.avg("intensidad"), 2).alias("intensidad_media"),
                     F.max("intensidad").alias("intensidad_max"),
                     F.round(F.avg("ocupacion"), 2).alias("ocupacion_media"),
                     F.round(F.avg("carga"), 2).alias("carga_media"),
                     F.round(F.avg("vmed"), 2).alias("vmed_media")))

    detalle = f"CSV landing -> Parquet punto/hora ({desde or 'inicio'} a {hasta or 'fin'})"
    with cronometro(spark, TRABAJO, "trafico_punto_hora", detalle) as r:
        (por_hora.repartition("anio", "mes")
                 .write.mode("overwrite").partitionBy("anio", "mes").parquet(TRAFICO_PUNTO_HORA))
        r["filas"] = spark.read.parquet(TRAFICO_PUNTO_HORA).count()

    resumen = (spark.read.parquet(TRAFICO_PUNTO_HORA)
               .groupBy("anio", "mes")
               .agg(F.sum("registros").alias("registros_15min"),
                    F.count("*").alias("filas_punto_hora"),
                    F.countDistinct("id").alias("puntos"))
               .orderBy("anio", "mes"))
    resumen.show(30, truncate=False)


def puntos(spark):
    """Catálogo oficial de puntos de medida: da el distrito y las coordenadas de cada `id`."""
    if not existe(spark, PUNTOS_TRAFICO_CSV):
        print(f"[aviso] No existe {PUNTOS_TRAFICO_CSV}: los análisis no podrán ubicar el histórico por distrito.")
        return
    with cronometro(spark, TRABAJO, "puntos_trafico") as r:
        cat = (spark.read.option("header", True).option("sep", ";").option("quote", '"')
               .option("encoding", "ISO-8859-1").csv(PUNTOS_TRAFICO_CSV)
               .select(F.trim("id").alias("id"),
                       F.when(F.col("tipo_elem").isin("M30", "C30"), "M30")
                        .otherwise(F.col("tipo_elem")).alias("tipo_via"),
                       F.col("nombre"),
                       F.col("distrito").cast("int").alias("cod_distrito"),
                       F.col("latitud").cast("double").alias("lat"),
                       F.col("longitud").cast("double").alias("lon"))
               .where(F.col("id").isNotNull())
               .withColumn("zona_id", F.when(F.col("cod_distrito").isNotNull(),
                                             F.format_string("D%02d", F.col("cod_distrito"))))
               .dropDuplicates(["id"]))
        cat.write.mode("overwrite").parquet(PUNTOS_TRAFICO)
        r["filas"] = spark.read.parquet(PUNTOS_TRAFICO).count()
    print(f"[puntos] {r['filas']} puntos de medida")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", help="AAAA-MM")
    ap.add_argument("--hasta", help="AAAA-MM")
    args = ap.parse_args()

    spark = crear_sesion(TRABAJO)
    preparar_esquema_analitica(spark)
    puntos(spark)
    if tiene_datos(spark, LANDING_TRAFICO):
        historico(spark, args.desde, args.hasta)
    else:
        print(f"[aviso] No existe {LANDING_TRAFICO}. Ejecuta antes: .\\hadoop.ps1 prepare y .\\hadoop.ps1 load")
    spark.stop()


if __name__ == "__main__":
    main()
