# Comparación tecnológica

SmartCity Analytics guarda y procesa datos urbanos reales de Madrid (2024–2025) con cuatro
tecnologías. Este documento compara PostgreSQL, MongoDB, Hadoop (HDFS + Hive) y Spark, justifica qué
dato vive en cada una y presenta una comparación experimental: **la misma pregunta resuelta en las
cuatro**, con el mismo resultado y distinto costo.

La página **Comparación tecnológica** del dashboard muestra lo mismo con los datos en vivo.

## 1. Matriz comparativa

| Criterio | PostgreSQL | MongoDB | Hadoop (HDFS + Hive) | Spark |
|---|---|---|---|---|
| Modelo de datos | Relacional (tablas, FK) | Documentos JSON/BSON | Archivos distribuidos + tablas externas | DataFrames distribuidos en memoria |
| Esquema | Rígido: 3FN, restricciones, triggers | Flexible, validado con `$jsonSchema` | Al leer (*schema-on-read*) | Inferido o declarado al leer |
| Estructura ideal | Estructurados y relacionados | Semiestructurados, variables por sensor | Históricos crudos, archivos grandes | Cualquier formato (Parquet, CSV, JDBC, Mongo) |
| Volumen cómodo | GB, millones de filas | GB–TB, millones de documentos | TB–PB | TB–PB |
| Lenguaje de consulta | SQL completo: joins, CTE, ventanas | Pipelines de agregación, geoespacial, texto | HiveQL (SQL por lotes) | DataFrames y Spark SQL |
| Consistencia | ACID con transacciones | ACID por documento | Escritura única, sin transacciones | No es un almacén |
| Escalabilidad | Vertical (+ particiones) | Horizontal (sharding) | Horizontal (más DataNodes) | Horizontal (más executors) |
| Latencia típica | Milisegundos | Milisegundos | Segundos a minutos | Segundos |
| Acceso rápido | Índices B-tree, particiones anuales | Índices compuestos, 2dsphere, parciales, texto | Particiones (carpetas `anio/mes`) | Poda de particiones, estadísticas de Parquet |
| Procesamiento | OLTP y analítica moderada | Operacional y agregaciones | Lotes (Tez; aquí en modo local) | Lotes en memoria, analítica avanzada |
| **En el proyecto** | Maestros, transporte EMT, resúmenes diarios, resultados analíticos | Lecturas IoT, alertas, eventos, incidentes | Data Lake: `raw`, `landing` (histórico de tráfico), `processed`, `analytics` | ETL al Data Lake, `mediciones_diarias`, 9 análisis |

## 2. Justificación

### Por estructura

- **PostgreSQL.** Territorio (distritos y barrios), sensores, variables, umbrales, organismos y
  transporte (rutas, paradas, recorridos, demanda) tienen relaciones fijas y reglas de integridad. Un
  sensor pertenece a un barrio y una variable a un tipo de sensor; un umbral es único por variable y
  período. El modelo en 3FN ([`normalizacion_3fn.md`](normalizacion_3fn.md)) lo garantiza con FK,
  `CHECK` y triggers.
- **MongoDB.** Cada estación mide variables distintas: una de aire mide 4 contaminantes y otra 11; el
  tráfico mide intensidad y carga; el clima, temperatura y viento. Un documento por lectura con su
  objeto `mediciones` evita tablas con decenas de columnas nulas, y un sensor nuevo no requiere
  migraciones.
- **HDFS + Hive.** El histórico de tráfico llega como CSV mensuales que nunca se modifican. Se guarda
  tal cual en HDFS y Hive le aplica un esquema al leerlo (tabla externa particionada por año y mes).
- **Spark.** No almacena: lee de las tres tecnologías, procesa y escribe resultados (Parquet en HDFS
  y tablas en PostgreSQL).

### Por volumen

| Dato | Volumen | Dónde |
|---|---:|---|
| Maestros y transporte EMT | ≈ 2,7 M filas | PostgreSQL |
| Resúmenes diarios (producidos por Spark) | 572 mil filas | PostgreSQL |
| Lecturas, alertas, eventos e incidentes IoT | ≈ 2,2 M documentos | MongoDB |
| Histórico de tráfico de 15 minutos (2 años) | ≈ 320 M registros, ≈ 19 GB | HDFS (bloques de 128 MB, replicación 2, 3 DataNodes) |

El histórico de tráfico es cuatro veces más grande que todo lo demás junto y solo se lee en lote. En
una base de datos necesitaría índices de varias veces su tamaño sin ganar consultas puntuales útiles.
En HDFS se reparte entre nodos y crece agregando DataNodes.

### Por procesamiento

- **Interactivo (dashboard, consultas puntuales):** PostgreSQL y MongoDB, con índices, responden en
  milisegundos.
- **Por lotes sobre todo el volumen:** Hive (SQL sobre archivos) y Spark (distribuido sobre YARN, en
  memoria).
- **Integración:** Spark lee HDFS, MongoDB (conector oficial) y PostgreSQL (JDBC). Calcula
  `mediciones_diarias` y los análisis, y devuelve resultados pequeños a PostgreSQL para el dashboard.

## 3. Comparación experimental

### Método

- Las mismas tres preguntas en las cuatro tecnologías, sobre los mismos datos.
- Una ejecución de calentamiento sin medir y tres ejecuciones medidas; se reporta la **mediana**. Las
  lecturas del CSV del histórico, que tardan minutos, se midieron una vez.
- Cada ejecución guarda su resultado, para verificar que todas las tecnologías dan la misma respuesta.
- La caché de resultados de Hive se verificó: con ella desactivada, los tiempos no cambian.
- Entorno: portátil con Docker Desktop (8 GB). HDFS con 3 DataNodes y Spark con 3 executors de 512 MB
  sobre YARN. Hive 4 ejecuta Tez en modo local dentro de HiveServer2. El histórico medido son 4 meses
  (enero y octubre de 2024 y 2025): **52 M registros, 3,2 GB de CSV**.
- Para reproducirlo:
  ```powershell
  docker compose --profile dashboard run --rm dashboard python -m comparacion.benchmark   # PostgreSQL, MongoDB, Hive
  .\hadoop.ps1 spark -Job benchmark                                                      # Spark
  ```
  Los resultados quedan en `analitica.benchmark` y `analitica.almacenamiento`.

### E1 · Consulta puntual: NO2 medio del sensor AIR-008 el 15/01/2025

| Tecnología | Cómo lo resuelve | Mediana | Resultado |
|---|---|---:|---:|
| PostgreSQL | Índice de la PK de `mediciones_diarias` | **0,5 ms** | 82,583 µg/m³ |
| MongoDB | Índice `{sensor_id, ts}`, 24 documentos | **0,7 ms** | 82,583 µg/m³ |
| Hive | Parquet con poda de particiones `tipo/anio` | 1,1 s | 82,583 µg/m³ |
| Spark | Parquet con poda de particiones, sobre YARN | 3,8 s | 82,583 µg/m³ |

### E2 · Agregación global: promedio de cada variable IoT (8,8 M observaciones)

| Tecnología | Cómo lo resuelve | Mediana | Resultado |
|---|---|---:|---:|
| PostgreSQL | `sum(promedio·n)/sum(n)` sobre 572 mil resúmenes diarios | **76 ms** | 40 variables; NO2 = 22,821 |
| Spark | Parquet en formato largo | 0,9 s | 40 variables; NO2 = 22,821 |
| Hive | Parquet en formato largo | 1,7 s | 40 variables; NO2 = 22,821 |
| MongoDB | `$objectToArray` + `$group` sobre 2,1 M documentos | 6,0 s | 40 variables; NO2 = 22,821 |

### E3 · Escaneo masivo: intensidad media mensual del histórico de tráfico

| Tecnología | Cómo lo resuelve | Mediana | Resultado (enero 2024) |
|---|---|---:|---:|
| Spark | Parquet agregado por punto y hora (capa `processed`) | **0,8 s** | 351,64 veh/h |
| Spark | CSV de 15 minutos, 3 executors | 18,2 s | 351,64 veh/h |
| Hive | CSV de 15 minutos, Tez local | 174,2 s | 351,64 veh/h |
| PostgreSQL | No aplica: solo guarda resúmenes diarios | — | — |
| MongoDB | No aplica: solo 57 puntos seleccionados, por hora (≈ 1 % del histórico) | — | — |

### Almacenamiento

| Tecnología | Objeto | Registros | Tamaño |
|---|---|---:|---:|
| HDFS | Histórico de tráfico en CSV (4 meses) | 52 M | 3,2 GB (6,3 GB con 2 réplicas) |
| HDFS | Histórico agregado por hora en Parquet | 13,5 M | 103 MB (205 MB con réplicas) |
| HDFS | Lecturas IoT en Parquet (formato largo) | 8,8 M observaciones | 30 MB (61 MB con réplicas) |
| MongoDB | `lecturas` (datos + índices) | 2,1 M documentos | 268 MB |
| PostgreSQL | `demanda_ruta` (datos + índices) | 2,7 M filas | 251 MB |
| PostgreSQL | `mediciones_diarias` (datos + índices) | 572 mil filas | 90 MB |

### Experimentos previos de cada motor

- **PostgreSQL, índice frente a recorrido completo** ([`04_comparacion_indices.sql`](../postgres/sql/04_comparacion_indices.sql)):
  la demanda de una línea durante 7 días tarda 114 ms con `Seq Scan` (17 281 bloques leídos) y
  0,09 ms con `Index Scan` (5 bloques), unas 1 300 veces menos.
- **MongoDB** ([`04_experimentos.js`](../mongodb/scripts/04_experimentos.js),
  [resultados](../mongodb/README.md#resultados-experimentales-213-m-de-lecturas-portátil-con-docker-desktop)):
  - Con índice frente a `COLLSCAN`: 0–9 ms frente a 0,8–1 s.
  - Una *time series collection* ocupa 18 veces menos y agrega 3 veces más rápido.
  - `insertMany` en lotes ingiere 29 veces más rápido que `insertOne`.
- **Spark:** el tiempo de cada paso del pipeline queda en `analitica.ejecuciones`. Por ejemplo, el ETL
  del CSV a Parquet de 52 M registros tarda ≈ 1 min.

## 4. Conclusiones

1. **Los índices dominan las consultas puntuales.** En E1, PostgreSQL y MongoDB responden en menos de
   1 ms, entre 1 500 y 7 500 veces antes que Hive y Spark. Estos dos no tienen índices: aun con poda de
   particiones abren archivos, y Spark además paga la planificación y el envío de tareas a YARN. En una
   consulta tan pequeña ese costo fijo domina, y por eso Spark resulta más lento que Hive.
2. **Preagregar es la optimización más efectiva.** En E2, PostgreSQL responde en 76 ms a partir de los
   resúmenes diarios. MongoDB recorre los 2,1 M documentos y tarda 80 veces más, con el mismo resultado.
   Esos resúmenes los calcula Spark: la capa analítica alimenta a la transaccional.
3. **Con volumen, la distribución y el formato importan más que el lenguaje.** En E3, Spark lee el
   mismo CSV 9,5 veces más rápido que Hive.
   - Spark reparte el trabajo entre 3 executors y procesa en memoria; Hive, en este entorno, ejecuta Tez
     en una sola JVM local.
   - Pasar el CSV a Parquet agregado (lo que hace `etl_trafico`) baja la consulta a menos de 1 s (×22) y
     el espacio en HDFS 30 veces.
4. **Cada tecnología guarda lo que le corresponde.**
   - Cargar el histórico de tráfico en PostgreSQL o MongoDB multiplicaría el almacenamiento por los
     índices para un dato que solo se lee en lote.
   - Llevar los maestros a HDFS perdería la integridad referencial y las respuestas en milisegundos.
5. **La arquitectura combinada usa cada tecnología en su punto fuerte.** PostgreSQL aporta integridad
   y SQL relacional. MongoDB, flexibilidad y latencia baja para el IoT. HDFS, almacenamiento distribuido,
   replicado y barato. Spark, el procesamiento masivo que conecta las tres.

### Limitaciones del experimento

- Una sola máquina con 8 GB: los "nodos" son contenedores que comparten disco y CPU. En un clúster real,
  HDFS y Spark escalarían con más máquinas, y la ventaja de Spark en E3 crecería con el volumen.
- Se midieron 4 de los 24 meses del histórico. Hive y Spark escalan de forma aproximadamente lineal con
  el volumen recorrido.
- Hive corre Tez en modo local. Configurar Tez sobre YARN lo distribuiría, pero necesitaría más memoria
  de la disponible.
