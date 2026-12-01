"""Análisis de la rúbrica con DataFrames y Spark SQL.

Fuentes (todas leídas por Spark de forma distribuida):
  HDFS processed/lecturas, eventos, alertas, incidentes   (ETL desde MongoDB)
  HDFS processed/trafico_punto_hora, puntos_trafico       (histórico completo de tráfico)
  PostgreSQL (JDBC): vw_resumen_sensores, distritos, ubicaciones (maestros relacionales)

Resultados: PostgreSQL esquema `analitica` (lo lee el dashboard) y HDFS /smartcity/analytics.

  #  Análisis de la rúbrica                    Tabla(s)                          Técnica principal
  1  Sensores que generan más información      sensores_actividad                DataFrame: groupBy, join, ventanas (dense_rank)
  2  Distribución geográfica de eventos        eventos_zona, eventos_sensor      Spark SQL: UNION, joins, SUM() OVER
  3  Evolución temporal de indicadores         evolucion_mensual, serie_diaria   Spark SQL: LAG, AVG() OVER (media móvil)
  4  Correlación entre variables               correlaciones                     DataFrame: pivot + corr (Pearson)
  5  Ranking de zonas con mayor actividad      ranking_zonas                     Spark SQL: CTE, LEFT JOIN, RANK, NTILE
  6  Tendencias por período                    tendencias                        DataFrame: hora / día de semana / estación
  7  Detección de anomalías                    anomalias, anomalias_resumen      DataFrame: z-score con ventanas por sensor
  8  Agrupamiento por categorías               categorias                        Spark SQL: GROUP BY + joins con maestros
  9  Comparación histórica entre años          comparacion_anual                 Spark SQL: meses comparables, LAG

Cubre filtros (where), agrupaciones, joins, agregaciones, ordenamientos y consultas temporales.
"""
from functools import reduce

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from comun import (ALERTAS, ANALYTICS, EVENTOS, INCIDENTES, LECTURAS, PUNTOS_TRAFICO, TRAFICO_PUNTO_HORA,
                   cronometro, crear_sesion, leer_pg, preparar_esquema_analitica, publicar,
                   tabla_local, tiene_datos)

TRABAJO = "analisis"

# Indicadores urbanos: (indicador, tipo de sensor, variable, etiqueta, unidad, tiene dato horario)
INDICADORES = [
    ("no2", "calidad_aire", "no2", "NO2", "µg/m³", True),
    ("pm10", "calidad_aire", "pm10", "PM10", "µg/m³", True),
    ("pm25", "calidad_aire", "pm25", "PM2.5", "µg/m³", True),
    ("o3", "calidad_aire", "o3", "O3", "µg/m³", True),
    ("temperatura", "clima", "temperatura", "Temperatura", "°C", True),
    ("humedad", "clima", "humedad", "Humedad relativa", "%", True),
    ("precipitacion", "clima", "precipitacion", "Precipitación", "mm", True),
    ("viento", "clima", "viento_ms", "Velocidad del viento", "m/s", True),
    ("ruido_laeq", "ruido", "laeq_24h", "Ruido LAeq 24 h", "dBA", False),
    ("consumo_energia", "energia", "consumo_kwh", "Consumo eléctrico (sintético)", "kWh", True),
    ("ocupacion_parking", "estacionamiento", "ocupacion_pct", "Ocupación de aparcamientos", "%", False),
    ("trafico_intensidad", "trafico", "intensidad", "Intensidad de tráfico (sensores IoT)", "veh/h", True),
    ("trafico_carga", "trafico", "carga", "Carga vial (sensores IoT)", "%", True),
]
# Indicadores calculados con el histórico completo de tráfico de HDFS.
INDICADORES_HIST = [
    ("hist_intensidad", "Intensidad de tráfico (histórico HDFS)", "veh/h"),
    ("hist_carga", "Carga vial (histórico HDFS)", "%"),
    ("hist_vmed_m30", "Velocidad media M-30 (histórico HDFS)", "km/h"),
]
UMBRAL_CONGESTION = 80   # % de carga vial
UMBRAL_Z = 3.0           # |z| a partir del cual un día es anómalo
MIN_DIAS_ANOMALIA = 30   # días mínimos de historia para estimar media y desviación


def union(dfs) -> DataFrame:
    return reduce(lambda a, b: a.unionByName(b, allowMissingColumns=True), dfs)


class Analisis:
    def __init__(self, spark):
        self.spark = spark
        self.hay_hist = tiene_datos(spark, TRAFICO_PUNTO_HORA) and tiene_datos(spark, PUNTOS_TRAFICO)
        if not self.hay_hist:
            print("[aviso] Sin histórico de tráfico procesado en HDFS: se usan solo los sensores IoT. "
                  "Ejecuta etl_trafico para incluirlo.")
        self.cargar_vistas()

    # ------------------------------------------------------------------ vistas base
    def cargar_vistas(self):
        sp = self.spark
        self.lecturas = sp.read.parquet(LECTURAS)
        self.lecturas.createOrReplaceTempView("lecturas")
        sp.read.parquet(EVENTOS).createOrReplaceTempView("eventos")
        sp.read.parquet(ALERTAS).createOrReplaceTempView("alertas")
        sp.read.parquet(INCIDENTES).createOrReplaceTempView("incidentes")

        # Maestros relacionales desde PostgreSQL (JDBC).
        self.sensores_pg = leer_pg(sp, "vw_resumen_sensores").cache()
        self.sensores_pg.createOrReplaceTempView("pg_sensores")
        leer_pg(sp, """(SELECT d.codigo AS zona_id, d.nombre AS zona, d.area,
                               AVG(u.latitud)::float8 AS lat, AVG(u.longitud)::float8 AS lon
                        FROM distritos d JOIN ubicaciones u ON u.id_distrito = d.id
                        GROUP BY d.codigo, d.nombre, d.area) t""").cache() \
            .createOrReplaceTempView("pg_distritos")

        cols = [("indicador", "string"), ("tipo", "string"), ("variable", "string"),
                ("etiqueta", "string"), ("unidad", "string"), ("horario", "boolean")]
        ind = tabla_local(sp, INDICADORES, cols)
        hist = tabla_local(sp, [(i, None, None, e, u, True) for i, e, u in INDICADORES_HIST], cols)
        self.indicadores = ind.unionByName(hist).cache()
        self.indicadores.createOrReplaceTempView("indicadores")

        # Media diaria de cada sensor y variable (base de varios análisis).
        self.obs_diaria = (self.lecturas
                           .groupBy("sensor_id", "tipo", "variable", "zona_id", "fecha")
                           .agg(F.avg("valor").alias("valor"), F.count("*").alias("n"))
                           .cache())
        self.obs_diaria.createOrReplaceTempView("obs_diaria")

        if self.hay_hist:
            puntos = sp.read.parquet(PUNTOS_TRAFICO).select("id", "zona_id", "nombre", "lat", "lon")
            self.hist = (sp.read.parquet(TRAFICO_PUNTO_HORA)
                         .join(F.broadcast(puntos), "id", "left"))
            self.hist.createOrReplaceTempView("trafico_hist")
            self.puntos = puntos

        # Serie diaria de la ciudad: un valor por indicador y día (media de los sensores).
        iot = (self.obs_diaria.join(F.broadcast(ind.select("indicador", "tipo", "variable")),
                                    ["tipo", "variable"])
               .groupBy("indicador", "fecha")
               .agg(F.avg("valor").alias("valor"), F.countDistinct("sensor_id").alias("sensores")))
        partes = [iot]
        if self.hay_hist:
            dia = (self.hist.groupBy("fecha")
                   .agg(F.avg("intensidad_media").alias("hist_intensidad"),
                        F.avg("carga_media").alias("hist_carga"),
                        F.avg(F.when(F.col("tipo_via") == "M30", F.col("vmed_media"))).alias("hist_vmed_m30"),
                        F.countDistinct("id").alias("sensores")))
            partes.append(dia.selectExpr(
                "fecha", "sensores",
                "stack(3, 'hist_intensidad', hist_intensidad, 'hist_carga', hist_carga, "
                "'hist_vmed_m30', hist_vmed_m30) AS (indicador, valor)").where("valor IS NOT NULL"))
        self.ciudad_diaria = union(partes).cache()
        self.ciudad_diaria.createOrReplaceTempView("ciudad_diaria")

    # ------------------------------------------------------------------ 1
    def sensores_actividad(self):
        """Sensores que generan más información (API DataFrame)."""
        por_sensor = (self.lecturas.groupBy("sensor_id", "tipo")
                      .agg(F.countDistinct("ts").alias("registros"),
                           F.count("*").alias("observaciones"),
                           F.countDistinct("variable").alias("variables"),
                           F.countDistinct("fecha").alias("dias_con_datos"),
                           F.min("ts").alias("primera_lectura"),
                           F.max("ts").alias("ultima_lectura"))
                      .join(self.sensores_pg.select(F.col("codigo").alias("sensor_id"),
                                                    F.col("nombre_sensor").alias("nombre"),
                                                    F.col("nombre_categoria").alias("categoria"),
                                                    F.col("distrito").alias("zona")),
                            "sensor_id", "left")
                      .withColumn("fuente", F.lit("MongoDB -> HDFS (IoT)")))
        partes = [por_sensor]
        if self.hay_hist:
            # Cada registro de 15 min trae 4 medidas: intensidad, ocupación, carga y velocidad.
            hist = (self.hist.groupBy("id", "tipo_via", "nombre", "zona_id")
                    .agg(F.sum("registros").alias("registros"),
                         F.countDistinct("fecha").alias("dias_con_datos"),
                         F.min("fecha").cast("timestamp").alias("primera_lectura"),
                         F.max("fecha").cast("timestamp").alias("ultima_lectura"))
                    .withColumn("observaciones", F.col("registros") * 4)
                    .withColumn("variables", F.lit(4))
                    .join(self.spark.table("pg_distritos").select("zona_id", "zona"), "zona_id", "left")
                    .select(F.concat(F.lit("PM-"), "id").alias("sensor_id"),
                            F.concat(F.lit("trafico_"), F.lower("tipo_via")).alias("tipo"),
                            "nombre", F.lit("Movilidad").alias("categoria"), "zona", "registros",
                            "observaciones", "variables", "dias_con_datos", "primera_lectura",
                            "ultima_lectura")
                    .withColumn("fuente", F.lit("HDFS histórico de tráfico")))
            # Solo los 100 puntos más activos: el histórico tiene miles de puntos.
            top = Window.orderBy(F.desc("observaciones"), "sensor_id")
            partes.append(hist.withColumn("_r", F.row_number().over(top))
                          .where("_r <= 100").drop("_r"))
        res = (union(partes)
               .withColumn("ranking", F.dense_rank().over(
                   Window.partitionBy("fuente").orderBy(F.desc("observaciones"))))
               .withColumn("ranking_en_tipo", F.dense_rank().over(
                   Window.partitionBy("fuente", "tipo").orderBy(F.desc("observaciones"))))
               .orderBy("fuente", "ranking"))
        return publicar(self.spark, res, "sensores_actividad")

    # ------------------------------------------------------------------ 2
    def eventos_geograficos(self):
        """Distribución geográfica de eventos, alertas y congestión (Spark SQL)."""
        congestion = ""
        if self.hay_hist:
            congestion = f"""
            UNION ALL
            SELECT zona_id, 'congestion_historica' AS origen, CONCAT('carga>={UMBRAL_CONGESTION}% ', tipo_via) AS categoria,
                   'alta' AS severidad, COUNT(*) AS eventos
            FROM trafico_hist
            WHERE carga_media >= {UMBRAL_CONGESTION} AND zona_id IS NOT NULL
            GROUP BY zona_id, tipo_via"""
        res = self.spark.sql(f"""
            WITH todos AS (
                SELECT zona_id, 'evento' AS origen, tipo_evento AS categoria, severidad, COUNT(*) AS eventos
                FROM eventos WHERE zona_id IS NOT NULL
                GROUP BY zona_id, tipo_evento, severidad
                UNION ALL
                SELECT zona_id, 'alerta' AS origen, variable AS categoria, nivel AS severidad, COUNT(*) AS eventos
                FROM alertas WHERE zona_id IS NOT NULL
                GROUP BY zona_id, variable, nivel
                {congestion}
            )
            SELECT d.zona_id, d.zona, d.area, d.lat, d.lon, t.origen, t.categoria, t.severidad, t.eventos,
                   SUM(t.eventos) OVER (PARTITION BY d.zona_id, t.origen) AS total_zona_origen,
                   ROUND(100.0 * t.eventos / SUM(t.eventos) OVER (PARTITION BY t.origen, t.categoria), 2)
                       AS pct_de_la_categoria
            FROM todos t
            JOIN pg_distritos d ON d.zona_id = t.zona_id
            ORDER BY t.origen, t.eventos DESC
        """)
        n = publicar(self.spark, res, "eventos_zona")

        # Nivel sensor (para el mapa): eventos y alertas en las coordenadas de cada sensor.
        por_sensor = self.spark.sql("""
            WITH ev AS (SELECT sensor_id, COUNT(*) AS eventos FROM eventos GROUP BY sensor_id),
                 al AS (SELECT sensor_id, COUNT(*) AS alertas,
                               SUM(CASE WHEN nivel = 'critica' THEN 1 ELSE 0 END) AS alertas_criticas
                        FROM alertas GROUP BY sensor_id)
            SELECT s.codigo AS sensor_id, s.nombre_sensor AS nombre, s.tipo_sensor, s.nombre_categoria AS categoria,
                   s.codigo_distrito AS zona_id, s.distrito AS zona,
                   CAST(s.latitud AS DOUBLE) AS lat, CAST(s.longitud AS DOUBLE) AS lon,
                   COALESCE(ev.eventos, 0) AS eventos, COALESCE(al.alertas, 0) AS alertas,
                   COALESCE(al.alertas_criticas, 0) AS alertas_criticas
            FROM pg_sensores s
            LEFT JOIN ev ON ev.sensor_id = s.codigo
            LEFT JOIN al ON al.sensor_id = s.codigo
            ORDER BY eventos + alertas DESC
        """)
        return n + publicar(self.spark, por_sensor, "eventos_sensor")

    # ------------------------------------------------------------------ 3
    def evolucion_temporal(self):
        """Evolución temporal de indicadores urbanos: mensual y diaria (Spark SQL, ventanas)."""
        mensual = self.spark.sql("""
            WITH m AS (
                SELECT c.indicador, YEAR(c.fecha) AS anio, MONTH(c.fecha) AS mes,
                       AVG(c.valor) AS valor, COUNT(*) AS dias_con_datos
                FROM ciudad_diaria c
                GROUP BY c.indicador, YEAR(c.fecha), MONTH(c.fecha)
            )
            SELECT m.indicador, i.etiqueta, i.unidad, m.anio, m.mes, MAKE_DATE(m.anio, m.mes, 1) AS periodo,
                   ROUND(m.valor, 3) AS valor, m.dias_con_datos,
                   ROUND(LAG(m.valor) OVER w, 3) AS valor_mes_anterior,
                   ROUND(100 * (m.valor - LAG(m.valor) OVER w) / NULLIF(LAG(m.valor) OVER w, 0), 2) AS variacion_pct,
                   ROUND(AVG(m.valor) OVER (PARTITION BY m.indicador ORDER BY m.anio, m.mes
                                            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 3) AS media_movil_3m
            FROM m JOIN indicadores i ON i.indicador = m.indicador
            WINDOW w AS (PARTITION BY m.indicador ORDER BY m.anio, m.mes)
            ORDER BY m.indicador, periodo
        """)
        n = publicar(self.spark, mensual, "evolucion_mensual")

        w = Window.partitionBy("indicador").orderBy("fecha")
        diaria = (self.ciudad_diaria
                  .join(self.indicadores.select("indicador", "etiqueta", "unidad"), "indicador")
                  .withColumn("media_movil_7d", F.round(F.avg("valor").over(w.rowsBetween(-6, 0)), 3))
                  .withColumn("media_movil_30d", F.round(F.avg("valor").over(w.rowsBetween(-29, 0)), 3))
                  .withColumn("valor", F.round("valor", 3))
                  .orderBy("indicador", "fecha"))
        return n + publicar(self.spark, diaria, "serie_diaria", mostrar=5)

    # ------------------------------------------------------------------ 4
    def correlaciones(self):
        """Correlación de Pearson entre pares de indicadores diarios de la ciudad (DataFrame)."""
        ancho = self.ciudad_diaria.groupBy("fecha").pivot("indicador").agg(F.first("valor")).cache()
        cols = sorted(c for c in ancho.columns if c != "fecha")
        pares = [(a, b) for i, a in enumerate(cols) for b in cols[i + 1:]]
        aggs = []
        for k, (a, b) in enumerate(pares):
            aggs.append(F.corr(a, b).alias(f"r{k}"))
            aggs.append(F.count(F.when(F.col(a).isNotNull() & F.col(b).isNotNull(), 1)).alias(f"n{k}"))
        fila = ancho.agg(*aggs).collect()[0]   # una sola pasada calcula todos los pares
        ancho.unpersist()

        datos = [(a, b, None if fila[f"r{k}"] is None else round(float(fila[f"r{k}"]), 4), int(fila[f"n{k}"]))
                 for k, (a, b) in enumerate(pares)]
        res = (tabla_local(self.spark, datos, [("variable_a", "string"), ("variable_b", "string"),
                                               ("pearson", "double"), ("dias", "bigint")])
               .where("dias >= 30 AND pearson IS NOT NULL AND NOT isnan(pearson)")
               .withColumn("abs_r", F.abs("pearson"))
               .withColumn("fuerza", F.when(F.col("abs_r") >= 0.7, "fuerte")
                                      .when(F.col("abs_r") >= 0.4, "moderada")
                                      .when(F.col("abs_r") >= 0.2, "débil").otherwise("nula"))
               .withColumn("sentido", F.when(F.col("pearson") >= 0, "directa").otherwise("inversa"))
               .orderBy(F.desc("abs_r"))
               .drop("abs_r"))
        return publicar(self.spark, res, "correlaciones", mostrar=15)

    # ------------------------------------------------------------------ 5
    def ranking_zonas(self):
        """Ranking de zonas (distritos) con mayor actividad (Spark SQL: CTE + ventanas)."""
        if self.hay_hist:
            trafico = f"""SELECT zona_id, AVG(intensidad_media) AS intensidad_media,
                                SUM(CASE WHEN carga_media >= {UMBRAL_CONGESTION} THEN 1 ELSE 0 END) AS horas_congestion
                         FROM trafico_hist WHERE zona_id IS NOT NULL GROUP BY zona_id"""
        else:
            trafico = f"""SELECT zona_id, AVG(CASE WHEN variable = 'intensidad' THEN valor END) AS intensidad_media,
                                SUM(CASE WHEN variable = 'carga' AND valor >= {UMBRAL_CONGESTION} THEN 1 ELSE 0 END) AS horas_congestion
                         FROM lecturas WHERE tipo = 'trafico' GROUP BY zona_id"""
        res = self.spark.sql(f"""
            WITH sens AS (SELECT codigo_distrito AS zona_id, COUNT(*) AS sensores FROM pg_sensores GROUP BY codigo_distrito),
                 obs  AS (SELECT zona_id, COUNT(*) AS observaciones FROM lecturas GROUP BY zona_id),
                 ev   AS (SELECT zona_id, COUNT(*) AS eventos FROM eventos GROUP BY zona_id),
                 al   AS (SELECT zona_id, COUNT(*) AS alertas,
                                 SUM(CASE WHEN nivel = 'critica' THEN 1 ELSE 0 END) AS alertas_criticas
                          FROM alertas GROUP BY zona_id),
                 tr   AS ({trafico}),
                 m AS (
                    SELECT d.zona_id, d.zona, d.area, d.lat, d.lon,
                           COALESCE(sens.sensores, 0) AS sensores,
                           COALESCE(obs.observaciones, 0) AS observaciones,
                           COALESCE(ev.eventos, 0) AS eventos,
                           COALESCE(al.alertas, 0) AS alertas,
                           COALESCE(al.alertas_criticas, 0) AS alertas_criticas,
                           ROUND(tr.intensidad_media, 2) AS intensidad_trafico,
                           COALESCE(tr.horas_congestion, 0) AS horas_congestion
                    FROM pg_distritos d
                    LEFT JOIN sens ON sens.zona_id = d.zona_id
                    LEFT JOIN obs  ON obs.zona_id  = d.zona_id
                    LEFT JOIN ev   ON ev.zona_id   = d.zona_id
                    LEFT JOIN al   ON al.zona_id   = d.zona_id
                    LEFT JOIN tr   ON tr.zona_id   = d.zona_id
                 ),
                 normalizado AS (
                    -- Cada métrica se lleva a 0..1 dividiendo por el máximo entre zonas.
                    SELECT *,
                           (  observaciones / NULLIF(MAX(observaciones) OVER (), 0)
                            + eventos / NULLIF(MAX(eventos) OVER (), 0)
                            + alertas / NULLIF(MAX(alertas) OVER (), 0)
                            + COALESCE(intensidad_trafico / NULLIF(MAX(intensidad_trafico) OVER (), 0), 0)
                            + horas_congestion / NULLIF(MAX(horas_congestion) OVER (), 0)
                           ) / 5 AS indice
                    FROM m
                 )
            SELECT RANK() OVER (ORDER BY indice DESC) AS ranking,
                   zona_id, zona, area, lat, lon, sensores, observaciones, eventos, alertas, alertas_criticas,
                   intensidad_trafico, horas_congestion,
                   ROUND(100 * indice, 2) AS indice_actividad,
                   NTILE(4) OVER (ORDER BY indice DESC) AS cuartil
            FROM normalizado
            ORDER BY ranking
        """)
        return publicar(self.spark, res, "ranking_zonas", mostrar=21)

    # ------------------------------------------------------------------ 6
    def tendencias(self):
        """Tendencias por período: hora del día (laborable / fin de semana), día de la semana y
        estación del año (API DataFrame)."""
        dow = F.dayofweek("fecha")                       # 1 = domingo ... 7 = sábado
        orden_dia = ((dow + 5) % 7) + 1                  # 1 = lunes ... 7 = domingo
        tipo_dia = F.when(dow.isin(1, 7), "fin_de_semana").otherwise("laborable")
        mes = F.month("fecha")
        orden_est = (F.when(mes.isin(12, 1, 2), 1).when(mes.isin(3, 4, 5), 2)
                      .when(mes.isin(6, 7, 8), 3).otherwise(4))
        estaciones = F.element_at(F.array(*[F.lit(x) for x in ("Invierno", "Primavera", "Verano", "Otoño")]), orden_est)
        dias = F.element_at(F.array(*[F.lit(x) for x in ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes",
                                                          "Sábado", "Domingo")]), orden_dia)

        # Perfil horario a partir de las lecturas horarias (solo indicadores con dato horario).
        horarios = self.indicadores.where("horario AND tipo IS NOT NULL").select("indicador", "tipo", "variable")
        horas = (self.lecturas.join(F.broadcast(horarios), ["tipo", "variable"])
                 .select("indicador", "fecha", "hora", "valor"))
        if self.hay_hist:
            horas = horas.unionByName(self.hist.select(F.lit("hist_intensidad").alias("indicador"), "fecha", "hora",
                                                       F.col("intensidad_media").alias("valor"))
                                      .where("valor IS NOT NULL"))
        perfil_horario = (horas.withColumn("tipo_periodo", F.concat(F.lit("hora_"), tipo_dia))
                          .groupBy("indicador", "tipo_periodo", F.col("hora").alias("orden"))
                          .agg(F.avg("valor").alias("valor"), F.count("*").alias("n"))
                          .withColumn("periodo", F.format_string("%02d:00", F.col("orden"))))

        por_dia = (self.ciudad_diaria.withColumn("orden", orden_dia).withColumn("periodo", dias)
                   .groupBy("indicador", "orden", "periodo")
                   .agg(F.avg("valor").alias("valor"), F.count("*").alias("n"))
                   .withColumn("tipo_periodo", F.lit("dia_semana")))
        por_estacion = (self.ciudad_diaria.withColumn("orden", orden_est).withColumn("periodo", estaciones)
                        .groupBy("indicador", "orden", "periodo")
                        .agg(F.avg("valor").alias("valor"), F.count("*").alias("n"))
                        .withColumn("tipo_periodo", F.lit("estacion")))

        res = (union([perfil_horario, por_dia, por_estacion])
               .join(self.indicadores.select("indicador", "etiqueta", "unidad"), "indicador")
               .withColumn("valor", F.round("valor", 3))
               .select("indicador", "etiqueta", "unidad", "tipo_periodo", "orden", "periodo", "valor", "n")
               .orderBy("indicador", "tipo_periodo", "orden"))
        return publicar(self.spark, res, "tendencias")

    # ------------------------------------------------------------------ 7
    def anomalias(self):
        """Detección de anomalías: días cuyo valor medio se aleja más de 3 desviaciones estándar
        de la media del propio sensor y variable (z-score con funciones de ventana)."""
        w = Window.partitionBy("sensor_id", "variable")
        ind = self.indicadores.where("tipo IS NOT NULL").select("tipo", "variable", "indicador")
        iot = (self.obs_diaria.join(F.broadcast(ind), ["tipo", "variable"])
               .select(F.lit("MongoDB -> HDFS (IoT)").alias("fuente"), "sensor_id", "tipo", "variable",
                       "zona_id", "fecha", "valor"))
        partes = [iot]
        if self.hay_hist:
            partes.append(self.hist.groupBy("id", "tipo_via", "zona_id", "fecha")
                          .agg(F.avg("intensidad_media").alias("valor"))
                          .where("valor IS NOT NULL")
                          .select(F.lit("HDFS histórico de tráfico").alias("fuente"),
                                  F.concat(F.lit("PM-"), "id").alias("sensor_id"),
                                  F.concat(F.lit("trafico_"), F.lower("tipo_via")).alias("tipo"),
                                  F.lit("intensidad").alias("variable"), "zona_id", "fecha", "valor"))
        base = (union(partes)
                .withColumn("media", F.avg("valor").over(w))
                .withColumn("desviacion", F.stddev_samp("valor").over(w))
                .withColumn("dias", F.count("*").over(w))
                .withColumn("z", (F.col("valor") - F.col("media")) / F.col("desviacion"))
                .where((F.col("dias") >= MIN_DIAS_ANOMALIA) & (F.col("desviacion") > 0)))
        res = (base.where(F.abs("z") >= UMBRAL_Z)
               .withColumn("direccion", F.when(F.col("z") > 0, "alta").otherwise("baja"))
               .join(self.spark.table("pg_distritos").select("zona_id", "zona"), "zona_id", "left")
               .select("fuente", "sensor_id", "tipo", "variable", "zona_id", "zona", "fecha",
                       F.round("valor", 3).alias("valor"), F.round("media", 3).alias("media"),
                       F.round("desviacion", 3).alias("desviacion"), F.round("z", 2).alias("z"), "direccion")
               .orderBy(F.desc(F.abs("z"))))
        n = publicar(self.spark, res, "anomalias")

        resumen = (self.spark.read.parquet(f"{ANALYTICS}/anomalias")
                   .groupBy("fuente", "tipo", "variable", "direccion")
                   .agg(F.count("*").alias("dias_anomalos"),
                        F.countDistinct("sensor_id").alias("sensores"),
                        F.max(F.abs("z")).alias("max_abs_z"),
                        F.min("fecha").alias("primera"), F.max("fecha").alias("ultima"))
                   .orderBy(F.desc("dias_anomalos")))
        return n + publicar(self.spark, resumen, "anomalias_resumen")

    # ------------------------------------------------------------------ 8
    def categorias(self):
        """Agrupamiento por categorías: categoría/tipo de sensor, tipo de vía, eventos por
        severidad e incidentes de Calle 30 por categoría y prioridad (Spark SQL)."""
        partes = [self.spark.sql("""
            WITH obs AS (SELECT sensor_id, COUNT(*) AS observaciones FROM lecturas GROUP BY sensor_id),
                 ev  AS (SELECT sensor_id, COUNT(*) AS eventos FROM eventos GROUP BY sensor_id),
                 al  AS (SELECT sensor_id, COUNT(*) AS alertas FROM alertas GROUP BY sensor_id),
                 g AS (
                    SELECT s.nombre_categoria AS categoria, s.tipo_sensor AS subcategoria,
                           COUNT(*) AS sensores,
                           SUM(CASE WHEN s.estado = 'activo' THEN 1 ELSE 0 END) AS sensores_activos,
                           COALESCE(SUM(obs.observaciones), 0) AS observaciones,
                           COALESCE(SUM(ev.eventos), 0) AS eventos,
                           COALESCE(SUM(al.alertas), 0) AS alertas
                    FROM pg_sensores s
                    LEFT JOIN obs ON obs.sensor_id = s.codigo
                    LEFT JOIN ev  ON ev.sensor_id  = s.codigo
                    LEFT JOIN al  ON al.sensor_id  = s.codigo
                    GROUP BY s.nombre_categoria, s.tipo_sensor
                 )
            SELECT 'categoria_sensor' AS agrupacion, categoria, subcategoria, metrica, CAST(valor AS DOUBLE) AS valor
            FROM g LATERAL VIEW STACK(5, 'sensores', sensores, 'sensores_activos', sensores_activos,
                                         'observaciones', observaciones, 'eventos', eventos,
                                         'alertas', alertas) s AS metrica, valor
        """), self.spark.sql("""
            SELECT 'evento_severidad' AS agrupacion, tipo_evento AS categoria, severidad AS subcategoria,
                   'eventos' AS metrica, CAST(COUNT(*) AS DOUBLE) AS valor
            FROM eventos GROUP BY tipo_evento, severidad
        """), self.spark.sql("""
            SELECT 'incidente_calle30' AS agrupacion, categoria, COALESCE(prioridad, 'sin prioridad') AS subcategoria,
                   metrica, valor
            FROM (SELECT categoria, prioridad, CAST(COUNT(*) AS DOUBLE) AS incidentes,
                         CAST(ROUND(100.0 * SUM(CASE WHEN estado = 'resuelto' THEN 1 ELSE 0 END) / COUNT(*), 2) AS DOUBLE) AS pct_resueltos
                  FROM incidentes GROUP BY categoria, prioridad) t
            LATERAL VIEW STACK(2, 'incidentes', incidentes, 'pct_resueltos', pct_resueltos) s AS metrica, valor
        """)]
        if self.hay_hist:
            partes.append(self.spark.sql("""
                SELECT 'tipo_via' AS agrupacion, tipo_via AS categoria, CAST(NULL AS STRING) AS subcategoria, metrica, valor
                FROM (SELECT tipo_via, CAST(COUNT(DISTINCT id) AS DOUBLE) AS puntos,
                             CAST(SUM(registros) AS DOUBLE) AS registros,
                             ROUND(AVG(intensidad_media), 2) AS intensidad_media,
                             ROUND(AVG(carga_media), 2) AS carga_media,
                             ROUND(AVG(vmed_media), 2) AS velocidad_media
                      FROM trafico_hist GROUP BY tipo_via) t
                LATERAL VIEW STACK(5, 'puntos', puntos, 'registros', registros, 'intensidad_media', intensidad_media,
                                      'carga_media', carga_media, 'velocidad_media', velocidad_media) s AS metrica, valor
            """))
        res = union(partes).orderBy("agrupacion", "categoria", "subcategoria", "metrica")
        return publicar(self.spark, res, "categorias", mostrar=30)

    # ------------------------------------------------------------------ 9
    def comparacion_anual(self):
        """Comparación histórica entre años. Para no comparar años incompletos, además del promedio
        anual se calcula el promedio solo con los meses que tienen datos en todos los años."""
        res = self.spark.sql("""
            WITH mensual AS (
                SELECT indicador, YEAR(fecha) AS anio, MONTH(fecha) AS mes, AVG(valor) AS valor, COUNT(*) AS dias
                FROM ciudad_diaria GROUP BY indicador, YEAR(fecha), MONTH(fecha)
            ),
            anios AS (SELECT indicador, COUNT(DISTINCT anio) AS n_anios FROM mensual GROUP BY indicador),
            comunes AS (
                SELECT m.indicador, m.mes
                FROM mensual m JOIN anios a ON a.indicador = m.indicador
                GROUP BY m.indicador, m.mes, a.n_anios
                HAVING COUNT(DISTINCT m.anio) = a.n_anios
            ),
            anual AS (
                SELECT m.indicador, m.anio,
                       AVG(m.valor) AS valor_anual,
                       SUM(m.dias) AS dias_con_datos,
                       COUNT(*) AS meses_con_datos,
                       AVG(CASE WHEN c.mes IS NOT NULL THEN m.valor END) AS valor_meses_comparables,
                       COUNT(c.mes) AS meses_comparables
                FROM mensual m LEFT JOIN comunes c ON c.indicador = m.indicador AND c.mes = m.mes
                GROUP BY m.indicador, m.anio
            )
            SELECT a.indicador, i.etiqueta, i.unidad, a.anio,
                   ROUND(a.valor_anual, 3) AS valor_anual, a.dias_con_datos, a.meses_con_datos,
                   ROUND(a.valor_meses_comparables, 3) AS valor_meses_comparables, a.meses_comparables,
                   ROUND(LAG(a.valor_meses_comparables) OVER w, 3) AS valor_anio_anterior,
                   ROUND(100 * (a.valor_meses_comparables - LAG(a.valor_meses_comparables) OVER w)
                         / NULLIF(LAG(a.valor_meses_comparables) OVER w, 0), 2) AS variacion_pct
            FROM anual a JOIN indicadores i ON i.indicador = a.indicador
            WINDOW w AS (PARTITION BY a.indicador ORDER BY a.anio)
            ORDER BY a.indicador, a.anio
        """)
        n = publicar(self.spark, res, "comparacion_anual", mostrar=40)

        volumen = self.spark.sql("""
            SELECT 'lecturas IoT' AS fuente, tipo AS categoria, anio, COUNT(*) AS registros FROM lecturas GROUP BY tipo, anio
            UNION ALL SELECT 'eventos', tipo_evento, YEAR(fecha), COUNT(*) FROM eventos GROUP BY tipo_evento, YEAR(fecha)
            UNION ALL SELECT 'alertas', variable, YEAR(fecha), COUNT(*) FROM alertas GROUP BY variable, YEAR(fecha)
            UNION ALL SELECT 'incidentes Calle 30', categoria, YEAR(fecha), COUNT(*) FROM incidentes GROUP BY categoria, YEAR(fecha)
        """ + ("""
            UNION ALL SELECT 'histórico tráfico HDFS', tipo_via, anio, SUM(registros) FROM trafico_hist GROUP BY tipo_via, anio
        """ if self.hay_hist else "") + " ORDER BY fuente, categoria, anio")
        return n + publicar(self.spark, volumen, "volumen_anual", mostrar=20)


def main():
    spark = crear_sesion(TRABAJO)
    preparar_esquema_analitica(spark)
    a = Analisis(spark)
    pasos = [
        ("1_sensores_actividad", a.sensores_actividad),
        ("2_eventos_geograficos", a.eventos_geograficos),
        ("3_evolucion_temporal", a.evolucion_temporal),
        ("4_correlaciones", a.correlaciones),
        ("5_ranking_zonas", a.ranking_zonas),
        ("6_tendencias", a.tendencias),
        ("7_anomalias", a.anomalias),
        ("8_categorias", a.categorias),
        ("9_comparacion_anual", a.comparacion_anual),
    ]
    for nombre, fn in pasos:
        print(f"\n######## {nombre}")
        with cronometro(spark, TRABAJO, nombre, "con histórico HDFS" if a.hay_hist else "solo IoT") as r:
            r["filas"] = fn()
    spark.stop()


if __name__ == "__main__":
    main()
