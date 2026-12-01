# Fase 5 — Spark sobre YARN (DataFrames y Spark SQL)

Spark procesa de forma distribuida los datos del Data Lake (HDFS) y deja los resultados en
PostgreSQL (esquema `analitica`) para el dashboard, y en HDFS (`/smartcity/analytics`).

## Arquitectura

```text
  contenedor spark (driver, deploy-mode client)
        │  spark-submit --master yarn
        ▼
  ResourceManager ──► NodeManager1 ─ executor ┐
                  ──► NodeManager2 ─ executor ├─ leen bloques de HDFS (3 DataNodes)
                  ──► NodeManager3 ─ executor ┘
        │
        ├── MongoDB ──(conector oficial)──► etl_lecturas ──► HDFS processed/ (Parquet)
        ├── HDFS landing/trafico_csv (CSV) ► etl_trafico  ──► HDFS processed/ (Parquet)
        ├── HDFS processed/lecturas ───────► mediciones_diarias ──► PostgreSQL mediciones_diarias
        └── HDFS processed/* + PostgreSQL (JDBC, maestros) ► analisis ──► PostgreSQL analitica.* + HDFS analytics/
```

Decisiones:

- **Spark sobre el YARN del proyecto**: HDFS almacena, YARN reparte CPU y memoria, Spark procesa.
  Los trabajos aparecen en `http://localhost:8088` (ResourceManager) y la Spark UI del trabajo en
  curso está en `http://localhost:4040`.
- **Misma imagen base que el clúster** (CentOS 7 + Java 8 + Hadoop 3.4.1): driver y executors usan
  la misma JVM. Se agrega Python solo al cliente; los executors no lo necesitan porque los trabajos
  usan **solo DataFrames y Spark SQL, sin UDF de Python** (todo corre en la JVM). Por la misma razón,
  las tablas pequeñas se crean con `comun.tabla_local` y no con `spark.createDataFrame(lista)`.
- **Capa `processed` en Parquet**: el CSV de tráfico (~320 M filas) se lee una sola vez y se agrega por
  punto y hora (~4x menos filas, columnar y comprimido); los análisis leen ese Parquet en segundos.
  Las lecturas de MongoDB pasan a formato largo (sensor, hora, variable, valor): un esquema fijo
  para sensores con variables distintas.
- **Resultados en PostgreSQL**: el dashboard los consulta al instante, sin lanzar Spark en vivo.

## Ejecución

Requisitos: clúster levantado (`.\hadoop.ps1 up`), histórico cargado en HDFS (`prepare` + `load`) y
PostgreSQL/MongoDB cargados (`.\cargar_todo.ps1`).

```powershell
.\hadoop.ps1 spark-build                     # imagen del cliente Spark (una vez)
.\hadoop.ps1 spark                           # pipeline completo (detiene Hive para liberar RAM)
.\hadoop.ps1 spark -Job analisis             # un solo trabajo
.\hadoop.ps1 spark -Job etl_trafico -JobArgs '--desde 2025-01 --hasta 2025-12'
```

Linux/macOS: `./hadoop.sh spark-build`, `./hadoop.sh spark [trabajo] [args]`.
En Git Bash hay que anteponer `MSYS_NO_PATHCONV=1`.

| Trabajo | Entrada → salida | Tiempo de referencia* |
|---|---|---:|
| `etl_lecturas` | MongoDB lecturas, eventos, alertas, incidentes → HDFS `processed/` | ~3,5 min |
| `etl_trafico` | HDFS `landing/trafico_csv` → `processed/trafico_punto_hora` y `puntos_trafico` | ~1,5 min por 4 meses |
| `mediciones_diarias` | HDFS `processed/lecturas` → PostgreSQL `mediciones_diarias` (572 mil filas) | ~45 s |
| `analisis` | 9 análisis → PostgreSQL `analitica.*` y HDFS `analytics/` | ~2–3 min |

\* Docker Desktop con 8 GB, 3 executors de 512 MB. Cada paso queda registrado en
`analitica.ejecuciones` (trabajo, paso, segundos, filas): sirve como evidencia para la comparación
experimental entre tecnologías.

## Análisis de la rúbrica

| # | Rúbrica | Tabla `analitica.` | Técnica |
|---|---|---|---|
| 1 | Sensores que generan más información | `sensores_actividad` | DataFrame: `groupBy`, `countDistinct`, join con PostgreSQL, `dense_rank` por fuente y por tipo |
| 2 | Distribución geográfica de eventos | `eventos_zona`, `eventos_sensor` | Spark SQL: `UNION ALL` de eventos, alertas y congestión histórica; join con distritos (centroides para el mapa); `SUM() OVER` |
| 3 | Evolución temporal de indicadores | `evolucion_mensual`, `serie_diaria` | Spark SQL: `LAG`, variación %, media móvil de 3 meses; medias móviles de 7 y 30 días |
| 4 | Correlación entre variables | `correlaciones` | DataFrame: `pivot` por indicador + `corr` (Pearson) de todos los pares en una sola pasada |
| 5 | Ranking de zonas con mayor actividad | `ranking_zonas` | Spark SQL: CTE, `LEFT JOIN`, normalización con `MAX() OVER ()`, `RANK`, `NTILE` |
| 6 | Tendencias por período | `tendencias` | Perfil horario (laborable / fin de semana), día de la semana y estación del año |
| 7 | Detección de anomalías | `anomalias`, `anomalias_resumen` | z-score por sensor y variable con ventanas (`avg`/`stddev` `OVER`), \|z\| ≥ 3 |
| 8 | Agrupamiento por categorías | `categorias` | Spark SQL: categoría/tipo de sensor (maestros), tipo de vía, severidad de eventos, incidentes; `STACK` a formato largo |
| 9 | Comparación histórica entre años | `comparacion_anual`, `volumen_anual` | Spark SQL: compara solo **meses con datos en todos los años** para no sesgar años incompletos; `LAG` |

Operaciones exigidas: **filtros** (`where`, poda de particiones `anio/mes`), **agrupaciones** (`groupBy`,
`GROUP BY`), **joins** (HDFS × PostgreSQL por JDBC, broadcast del catálogo de puntos), **agregaciones**
(`avg`, `sum`, `countDistinct`, `corr`, `stddev`), **ordenamientos** (`orderBy`, `RANK`) y
**consultas temporales** (fechas locales de Madrid, ventanas móviles, `LAG`).

Indicadores: NO2, PM10, PM2.5, O3, temperatura, humedad, precipitación, viento, ruido LAeq,
consumo eléctrico (sintético), ocupación de aparcamientos, tráfico de los sensores IoT y, del
histórico completo de HDFS, intensidad, carga y velocidad de la M-30.

## Notas

- En el histórico, la M-30 aparece como `M30` o `C30` según el mes; Spark los unifica en `tipo_via = M30`.
- En Spark, `NaN > 0` es verdadero: los valores `NaN` de la fuente se descartan de forma explícita.
- Memoria: con 8 GB en Docker caben 3 executors de 512 MB. Si WSL tiene más memoria
  (`%UserProfile%\.wslconfig`, `memory=12GB`), se puede subir `spark.executor.memory` en
  [`conf/spark-defaults.conf`](conf/spark-defaults.conf) sin tocar el código.
