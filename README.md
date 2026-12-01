# SmartCity Analytics — Madrid (CE3101, II Semestre 2026)

Arquitectura de datos urbanos con **datos abiertos reales** del Ayuntamiento de Madrid y de la
EMT (2024–2025). Cada tecnología guarda el tipo de dato para el que es más adecuada.

| Motor | Qué guarda | Volumen |
|---|---|---:|
| **PostgreSQL** ([`postgres/`](postgres/README.md)) | Datos estructurados y relacionales: territorio (distritos, barrios), sensores, variables, umbrales, organismos y transporte público (rutas, paradas, recorridos, flota, demanda de viajeros). **Fuente de verdad de los maestros.** | ≈ 2,74 M filas |
| **MongoDB** ([`mongodb/`](mongodb/README.md)) | Datos semiestructurados de los sensores IoT: lecturas (cada estación mide variables distintas), alertas, eventos e incidentes con texto libre. | ≈ 2,19 M documentos |
| **Hadoop / Spark** ([`hadoop/`](hadoop/README.md), [`spark/`](spark/README.md)) | Histórico completo de tráfico (314 M registros, 17,4 GB) en HDFS y procesamiento distribuido con Spark sobre YARN: produce `mediciones_diarias` y las tablas analíticas (`analitica.*`) en PostgreSQL. | — |

## Flujo de datos

```
datos.madrid.es / datos.emtmadrid.es
        │  ingesta/descargar_madrid.py   (56 archivos, ~2,2 GB, con manifiesto de procedencia)
        ▼
  data/raw/madrid/
        │
        ├──► PostgreSQL   ELT: extractor → staging → 02_carga.sql (DML)   maestros + transporte EMT
        │         │
        │         ▼  (sensores, barrios, distritos y umbrales)
        └──► MongoDB      mongodb/importador  lecturas, alertas, eventos, incidentes
```

## Cómo recrear todo

Requisito único: Docker Desktop.

```powershell
docker compose run --rm ingesta     # 1. descarga los datos abiertos (una vez)
.\cargar_todo.ps1                   # 2. Windows: PostgreSQL y luego MongoDB (~3 min)
sh cargar_todo.sh                   #    Linux / macOS / Git Bash
```

`cargar_todo` es destructivo y repetible: reinicializa el esquema de PostgreSQL, extrae los
archivos crudos a staging, carga maestros y transporte con DML (`02_carga.sql`) y luego recrea
las colecciones de MongoDB, importa leyendo los maestros de PostgreSQL y crea los índices.

Conexiones locales:
- PostgreSQL: `postgresql://smartcity:smartcity@localhost:5432/smartcity`
- MongoDB: `mongodb://localhost:27017`, base `smartcity`

## Estructura

| Carpeta | Contenido |
|---|---|
| [`ingesta/`](ingesta/) | Descarga de datos abiertos, lectura común de archivos crudos y territorio (barrios, conversión UTM) |
| [`postgres/`](postgres/README.md) | Scripts SQL (esquema, carga, consultas, índices) y extractor de los archivos crudos a staging |
| [`mongodb/`](mongodb/README.md) | Scripts de mongosh (esquema, índices, CRUD, consultas, experimentos), importador y consultas para el dashboard |
| [`data/raw/`](data/raw/README.md) | Datos crudos (no versionados), fuentes y licencias |
| [`docker/python/`](docker/python/) | Imagen de Python que comparten la ingesta, el extractor y el importador |
| [`spark/`](spark/README.md) | Trabajos PySpark sobre YARN: ETL al Data Lake, `mediciones_diarias` y los 9 análisis |
| [`dashboard/`](dashboard/README.md) | Dashboard integrado en Streamlit |
| [`comparacion/`](comparacion/benchmark.py) | Comparación experimental: la misma pregunta en las cuatro tecnologías |
| [`docs/`](docs/) | [Comparación tecnológica](docs/comparacion_tecnologica.md) y [normalización 3FN](docs/normalizacion_3fn.md) |

## Fuentes y licencias

Ayuntamiento de Madrid (CC BY 4.0) y EMT de Madrid (condiciones de uso de la EMT y ODC-By). El
detalle de cada archivo está en [`data/raw/README.md`](data/raw/README.md). Lo único sintético es
el consumo eléctrico horario (no hay dato abierto) y el ciclo de atención de las alertas; ambos
están marcados como tales en los datos.

## Hadoop/HDFS + Hive — Fase 4

La capa histórica distribuida está implementada en [`hadoop/`](hadoop/README.md) mediante un overlay de Docker Compose (`docker-compose.hadoop.yml`): 1 NameNode, 3 DataNodes con replicación 2, YARN con 3 NodeManagers y HiveServer2. El histórico completo de tráfico (mediciones de 15 minutos) se conserva en HDFS y se expone como una tabla externa Hive particionada por año y mes.

Inicio rápido en Windows:

```powershell
.\hadoop.ps1 up
.\hadoop.ps1 prepare -LimitMonths 2   # primero validar con una muestra
.\hadoop.ps1 load
.\hadoop.ps1 hive-init
.\hadoop.ps1 hive-query
.\hadoop.ps1 demo
```

Para la ejecución final se repite `prepare` sin `-LimitMonths` y se vuelve a cargar HDFS. Véase [`hadoop/README.md`](hadoop/README.md) para la estructura, conceptos y evidencias requeridas para la defensa.

## Spark sobre YARN — Fase 5

Los trabajos PySpark ([`spark/`](spark/README.md)) se envían al YARN del clúster: llevan las lecturas
de MongoDB y el histórico de tráfico a Parquet en HDFS, llenan `mediciones_diarias` y calculan los 9
análisis de la rúbrica (actividad de sensores, distribución geográfica, evolución temporal,
correlaciones, ranking de zonas, tendencias, anomalías, categorías y comparación entre años).

```powershell
.\hadoop.ps1 spark-build   # una vez
.\hadoop.ps1 spark         # pipeline completo
```

## Dashboard integrado

[`dashboard/`](dashboard/README.md): interfaz en Streamlit que consulta PostgreSQL, MongoDB,
Hadoop/Hive y los resultados de Spark, con KPIs de movilidad, ambiente, energía e IoT, mapas,
filtros por período y distrito y tabla de detalle.

```powershell
docker compose --profile dashboard up -d --build dashboard    # http://localhost:8501
```
