# Fase 4 — Hadoop/HDFS + Hive

Esta fase agrega almacenamiento distribuido real al proyecto sin modificar PostgreSQL ni MongoDB.

## Arquitectura

```text
                    HDFS
              ┌── NameNode ──┐
              │              │
        DataNode 1      DataNode 2      DataNode 3
              └──── replicación = 2 ────────┘
                     │
                     ├── RAW (archivos originales)
                     ├── LANDING (CSV tráfico particionado)
                     ├── PROCESSED (reservado para Spark)
                     └── ANALYTICS (reservado para resultados)

                    YARN
             ResourceManager
              /      |      \
          NM 1      NM 2     NM 3
                    │
                  Hive
```

## Por qué estas decisiones

- **3 DataNodes**: permiten demostrar distribución entre nodos y pérdida de un nodo sin representar un clúster innecesariamente grande para una PC de 32 GB RAM.
- **Replicación 2**: mantiene dos copias de cada bloque y reduce el costo de almacenamiento respecto a replicación 3.
- **Bloques de 128 MB**: tamaño estándar apropiado para archivos históricos grandes y evita millones de archivos/bloques pequeños.
- **RAW + LANDING**: los ZIP originales se preservan sin alterar; Hive necesita los CSV descomprimidos para consultar el histórico.
- **Particiones `anio`/`mes`**: el histórico ya está naturalmente separado por mes y permite partition pruning en Hive y posteriormente Spark.
- **YARN**: reparte CPU y memoria entre los 3 NodeManagers; sobre él corren los trabajos de Spark (fase 5).
- **Hive 4 y Tez**: Hive 4 ya no usa MapReduce (ignora `hive.execution.engine=mr`) y compila cada consulta a un
  DAG de Tez. La imagen oficial lo ejecuta en **modo local** (`tez.local.mode=true`): el DAG corre dentro de
  HiveServer2 leyendo los bloques de HDFS, sin repartirse en YARN. Con 8 GB de RAM es la opción estable; Tez
  sobre YARN necesitaría publicar sus librerías en HDFS y reservar memoria para su ApplicationMaster.

## Versiones

- Hadoop: `apache/hadoop:3.4.1`
- Hive: `apache/hive:4.1.0`

Se fija Hadoop 3.4.1 porque es la versión con la que Apache Hive 4.1.0 declara compatibilidad.

## 0. Requisitos

- Docker Desktop encendido.
- Datos descargados, al menos tráfico:

```powershell
docker compose run --rm ingesta trafico
```

## 1. Levantar el clúster

Windows:

```powershell
.\hadoop.ps1 up
```

Linux/macOS:

```bash
./hadoop.sh up
```

Interfaces:

- NameNode: http://localhost:9870
- ResourceManager: http://localhost:8088
- HiveServer2 UI: http://localhost:10002
- DataNodes: http://localhost:9864, `9865`, `9866`

## 2. Cargar el histórico de tráfico a HDFS

Recomendado: descomprimir cada ZIP en memoria y enviarlo directo a HDFS (`hdfs dfs -put -` dentro
del NameNode). No escribe los 17,4 GB de CSV en el disco local, lo que importa porque el proyecto vive
en una carpeta sincronizada (OneDrive). Los meses ya cargados se saltan.

```powershell
.\hadoop.ps1 load-trafico -LimitMonths 2   # prueba rápida
.\hadoop.ps1 load-trafico                  # los 24 meses (~30 min)
```

El manifiesto de procedencia (bytes y sha256 de cada mes) queda en
`/smartcity/landing/_manifiestos/trafico_csv.csv`.

Alternativa original, en dos pasos: `prepare` extrae los CSV a `data/hadoop/landing/trafico/` (no
versionado) y `load` los sube.

## 3. Cargar la capa RAW

```powershell
.\hadoop.ps1 load
```

Copia los archivos originales (ZIP y CSV) a `/smartcity/raw`. Si no hay CSV locales en
`data/hadoop/landing`, deja la capa LANDING como está.

Se crea:

```text
/smartcity/
├── raw/
│   ├── manifiestos/
│   ├── trafico_zip/
│   ├── aire/
│   ├── meteo/
│   ├── ruido/
│   ├── incidentes/
│   ├── parking/
│   └── transporte/
├── landing/
│   └── trafico_csv/
│       ├── anio=2024/mes=01/...
│       └── anio=2025/mes=12/...
├── processed/
└── analytics/
```

## 4. Crear tabla Hive

```powershell
.\hadoop.ps1 hive-init
```

La tabla `smartcity.trafico_historico` es **EXTERNAL**: Hive almacena metadatos, mientras los datos permanecen en HDFS.

## 5. Ejecutar las consultas Hadoop/Hive

```powershell
.\hadoop.ps1 hive-query
```

Incluye conteos por sensor, sensor con mayor volumen, promedios históricos, congestión, errores, evolución horaria, velocidad M30 y comparación entre años.

## 6. Demostración de comandos HDFS obligatorios

```powershell
.\hadoop.ps1 demo
```

El script ejecuta y deja evidencia de:

- `hdfs dfs -mkdir`
- `hdfs dfs -put`
- `hdfs dfs -ls`
- `hdfs dfs -cat`
- `hdfs dfs -get`
- `hdfs dfs -rm`
- `hdfs fsck ... -blocks -locations`

## 7. Verificar distribución

```powershell
.\hadoop.ps1 status
```

Para demostrar los bloques de un archivo concreto:

```powershell
docker compose -f docker-compose.yml -f docker-compose.hadoop.yml --profile hadoop exec namenode \
  hdfs fsck /smartcity/landing/trafico_csv -files -blocks -locations
```

El resultado debe mostrar bloques ubicados en distintos DataNodes y dos réplicas por bloque.

## 8. Detener sin borrar datos

```powershell
.\hadoop.ps1 stop
```

## 9. Reiniciar completamente la fase Hadoop

```powershell
.\hadoop.ps1 reset
```

**Advertencia:** elimina los volúmenes HDFS y el metastore de Hive.

## Evidencias para la defensa

Capturar:

1. UI del NameNode mostrando 3 DataNodes activos.
2. `hdfs dfsadmin -report`.
3. `hdfs fsck ... -blocks -locations` mostrando replicación 2.
4. estructura `/smartcity` con `hdfs dfs -ls -R`.
5. consulta Hive sobre varios meses.
6. UI de YARN (`localhost:8088`) con los trabajos de Spark: Hive 4 ejecuta Tez en modo local y no aparece ahí.
7. Tiempos de la comparación experimental entre motores: [`docs/comparacion_tecnologica.md`](../docs/comparacion_tecnologica.md).

Los textos de evidencia (`dfsadmin`, `fsck`, estructura, comandos y consultas) se generan con
`.\hadoop.ps1 evidencias` en [`docs/evidencias/`](../docs/evidencias/).
