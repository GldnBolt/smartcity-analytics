"""Resumen diario de las lecturas IoT -> PostgreSQL mediciones_diarias.

Cierra el flujo entre tecnologías: MongoDB (lecturas crudas) -> HDFS (processed/lecturas) ->
Spark (agregación distribuida) -> PostgreSQL (tabla relacional particionada por año, con FK a
sensores y variables). Las consultas Q07, Q08, Q12 y Q17 de postgres/sql/03_consultas.sql
dependen de esta tabla.

La recarga es idempotente: vacía la tabla y la vuelve a llenar (la PK impide duplicados).
"""
from pyspark.sql import functions as F

from comun import (LECTURAS, cronometro, crear_sesion, escribir_pg, leer_pg, pg_ejecutar,
                   preparar_esquema_analitica, tiene_datos)

TRABAJO = "mediciones_diarias"


def main():
    spark = crear_sesion(TRABAJO)
    preparar_esquema_analitica(spark)
    if not tiene_datos(spark, LECTURAS):
        raise SystemExit(f"No existe {LECTURAS}. Ejecuta antes el trabajo etl_lecturas.")

    spark.read.parquet(LECTURAS).createOrReplaceTempView("lecturas")
    leer_pg(spark, "sensores").select("id_sensor", "codigo", "tipo_sensor") \
        .createOrReplaceTempView("pg_sensores")
    leer_pg(spark, "variables").select("id", "tipo_sensor", "codigo") \
        .createOrReplaceTempView("pg_variables")

    # Spark SQL: agregación diaria + joins con los maestros relacionales (PostgreSQL vía JDBC).
    # La fecha ya es la fecha local de Madrid (la calculó etl_lecturas).
    diario = spark.sql("""
        WITH por_dia AS (
            SELECT sensor_id, tipo, variable, fecha,
                   AVG(valor) AS promedio, MIN(valor) AS minimo, MAX(valor) AS maximo,
                   COUNT(*)   AS n_lecturas
            FROM lecturas
            GROUP BY sensor_id, tipo, variable, fecha
        )
        SELECT s.id_sensor, v.id AS id_variable, d.fecha,
               -- NUMERIC(18,6); el acotado evita que el redondeo rompa minimo <= promedio <= maximo
               CAST(LEAST(GREATEST(d.promedio, d.minimo), d.maximo) AS DECIMAL(18,6)) AS promedio,
               CAST(d.minimo AS DECIMAL(18,6)) AS minimo,
               CAST(d.maximo AS DECIMAL(18,6)) AS maximo,
               CAST(d.n_lecturas AS INT)       AS n_lecturas,
               d.sensor_id, d.variable
        FROM por_dia d
        LEFT JOIN pg_sensores  s ON s.codigo = d.sensor_id
        LEFT JOIN pg_variables v ON v.tipo_sensor = d.tipo AND v.codigo = d.variable
    """).cache()

    sin_maestro = (diario.where(F.col("id_sensor").isNull() | F.col("id_variable").isNull())
                   .groupBy("sensor_id", "variable").count())
    if sin_maestro.limit(1).count():
        print("[aviso] Combinaciones sin sensor o variable en PostgreSQL (no se cargan):")
        sin_maestro.orderBy(F.desc("count")).show(20, truncate=False)

    carga = (diario.where(F.col("id_sensor").isNotNull() & F.col("id_variable").isNotNull())
             .select("id_sensor", "id_variable", "fecha", "promedio", "minimo", "maximo", "n_lecturas"))

    with cronometro(spark, TRABAJO, "carga_postgres", "HDFS lecturas -> PostgreSQL mediciones_diarias") as r:
        pg_ejecutar(spark, "TRUNCATE public.mediciones_diarias")
        escribir_pg(carga, "public.mediciones_diarias", modo="append", conexiones=4)
        pg_ejecutar(spark, "ANALYZE public.mediciones_diarias")
        r["filas"] = carga.count()

    print(f"[mediciones_diarias] {r['filas']} filas cargadas en PostgreSQL")
    (leer_pg(spark, """(SELECT s.tipo_sensor, COUNT(*) AS filas, MIN(m.fecha) AS desde,
                               MAX(m.fecha) AS hasta, COUNT(DISTINCT m.id_sensor) AS sensores
                        FROM mediciones_diarias m JOIN sensores s USING (id_sensor)
                        GROUP BY s.tipo_sensor) t""")
     .orderBy("tipo_sensor").show(truncate=False))
    diario.unpersist()
    spark.stop()


if __name__ == "__main__":
    main()
