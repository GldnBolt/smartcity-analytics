# Guía para la defensa

Guion, demostración y preguntas probables, ordenados según la rúbrica. Está pensado para **60 minutos**:
unos 45 de presentación con demostración en vivo y 15 de preguntas. Si las preguntas van aparte, los
bloques 3 a 7 pueden extenderse.

## 1. Cómo arrancar el proyecto

Todo se ejecuta desde **PowerShell** en la carpeta del proyecto. Hay dos casos:

- **A.** La computadora de la defensa ya tiene los datos cargados: solo se encienden los servicios
  (~10 minutos, contando un trabajo de Spark de 5 minutos).
- **B.** Es otra computadora: hay que cargar todo desde cero (≈1,5–2 horas). Se hace **el día anterior**.

### 1.A Día de la defensa (datos ya cargados), 30 minutos antes

**0. Preparar la máquina**

- Cerrar juegos, Steam, Discord y todo lo que no se use. Con 16 GB, si Windows se queda sin RAM libre,
  Docker Desktop se cuelga ("Starting the Docker Engine…").
- Abrir Docker Desktop y esperar a que diga *Engine running*.

**1. Permitir los scripts en esta ventana** (no cambia la configuración del sistema):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

**2. PostgreSQL y el clúster Hadoop** (NameNode, 3 DataNodes, YARN y Hive; 1–2 min):

```powershell
docker compose up -d --wait postgres
.\hadoop.ps1 up
```

**3. Un trabajo de Spark para que YARN tenga algo que mostrar** (~5 min). YARN no guarda el historial de
aplicaciones entre reinicios: sin este paso, http://localhost:8088 aparece vacío. Esta acción detiene
Hive para liberar RAM; el paso 4 lo vuelve a levantar.

```powershell
.\hadoop.ps1 spark -Job analisis
```

**4. MongoDB, Hive de nuevo y el dashboard:**

```powershell
docker compose up -d --wait mongo
.\hadoop.ps1 up
docker compose --profile dashboard up -d dashboard
```

**5. Abrir en el navegador**

| Qué | Dirección |
|---|---|
| Dashboard | http://localhost:8501 |
| NameNode (HDFS) | http://localhost:9870 |
| YARN | http://localhost:8088 |

**6. Comprobar**

- [ ] Dashboard → **Resumen**: las cuatro tarjetas de tecnología en verde.
- [ ] http://localhost:9870 muestra 3 DataNodes vivos.
- [ ] http://localhost:8088 muestra 3 NodeManagers y la aplicación `smartcity-analisis` terminada.
- [ ] Dashboard → **Hadoop y Hive**: ejecutar una vez *temperatura promedio* (2 s) para calentar Hive.
- [ ] Pestañas abiertas: dashboard, NameNode, YARN y una terminal en la carpeta del proyecto.
- [ ] Plan B a mano: `docs/evidencias/` (salidas de HDFS y Hive) y capturas de cada página del dashboard.

**Comandos para las demostraciones en vivo**

```powershell
.\hadoop.ps1 demo          # HDFS: mkdir, put, ls, cat, get, rm y los bloques de un mes con sus réplicas
.\hadoop.ps1 status        # DataNodes, NodeManagers y espacio usado

# PostgreSQL: consola psql; copiar y pegar una consulta (por ejemplo Q24 o Q26) de postgres/sql/03_consultas.sql
docker compose exec postgres psql -U smartcity -d smartcity

# MongoDB: consultas obligatorias
docker compose exec mongo mongosh /scripts/03_consultas_obligatorias.js
```

La tolerancia a fallos (apagar un DataNode) tiene sus comandos exactos en la sección 2.1.

**No ejecutar en vivo**

| Comando | Por qué |
|---|---|
| `.\cargar_todo.ps1` | **Borra** PostgreSQL y MongoDB y los vuelve a cargar |
| `.\hadoop.ps1 spark` (completo) | Tarda ~25 min y compite por la RAM; se muestran sus resultados y tiempos (`analitica.ejecuciones`) |
| `.\hadoop.ps1 reset` | **Borra HDFS** y el metastore de Hive |

**Al terminar** (no borra nada; la próxima vez se vuelve a empezar por el paso 1):

```powershell
.\hadoop.ps1 stop
docker compose --profile dashboard stop
```

### 1.B Otra computadora (desde cero, el día anterior)

Requisitos: Docker Desktop, Python 3 y git. Con 16 GB de RAM conviene dar 10 GB a Docker creando
`%UserProfile%\.wslconfig` con:

```ini
[wsl2]
memory=10GB
```

Luego ejecutar `wsl --shutdown` y volver a abrir Docker Desktop.

```powershell
git clone https://github.com/GldnBolt/smartcity-analytics.git
cd smartcity-analytics
git checkout DEV                                  # hasta hacer el merge a main
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

docker compose run --rm ingesta                   # 1. datos abiertos (~2,2 GB, ~10 min)
.\cargar_todo.ps1                                 # 2. PostgreSQL y MongoDB (~3 min)
.\hadoop.ps1 up                                   # 3. clúster Hadoop
.\hadoop.ps1 load-trafico                         # 4. histórico de tráfico a HDFS (~45 min)
.\hadoop.ps1 load                                 # 5. capa RAW (archivos originales)
.\hadoop.ps1 spark-build                          # 6. imagen de Spark (~5 min)
.\hadoop.ps1 spark                                # 7. ETL, mediciones diarias y 9 análisis (~25 min)
.\hadoop.ps1 up                                   # 8. vuelve a levantar Hive (lo detuvo el paso 7)
.\hadoop.ps1 hive-init                            # 9. tablas de Hive (después de Spark: usa su Parquet)
docker compose --profile dashboard up -d --build dashboard
```

- **Archivo de ruido:** el servidor de madrid.es rechaza la descarga automática (403). El paso 1 indica
  el enlace: se abre en el navegador, se guarda como `data\raw\madrid\ruido\ruido_diario_desde1998.csv`
  y se ejecuta `docker compose run --rm ingesta ruido`. Hay que hacerlo **antes** del paso 2.
- **Comparación experimental (opcional, ~30 min):** para volver a medir en esa máquina,
  `docker compose --profile dashboard run --rm dashboard python -m comparacion.benchmark` (con Hive
  encendido) y luego `.\hadoop.ps1 spark -Job benchmark`.
- **Si Docker se cuelga** en "Starting the Docker Engine…": cerrar Docker Desktop, ejecutar
  `wsl --shutdown` y abrirlo de nuevo. Los datos están en volúmenes y no se pierden.

## 2. Guion (60 min)

Conviene que cada integrante presente al menos un bloque. Los bloques marcados con ▶ son demostración en
vivo.

| Min | Bloque | Qué mostrar | Rúbrica |
|---:|---|---|---|
| 0–4 | 1. Problema y datos | Ciudad inteligente con datos abiertos **reales** de Madrid y EMT 2024–2025; fuentes y licencias; volumen por tecnología (tabla del README); qué es sintético (solo el consumo eléctrico) | — |
| 4–10 | 2. Arquitectura y elección de tecnologías | Diagrama del flujo (README); dashboard → **Comparación tecnológica**: matriz y justificación por estructura, volumen y procesamiento | 1 |
| 10–17 | 3. PostgreSQL | Diagrama relacional; 3FN con dos ejemplos (categoría en `tipos_sensor`, distrito en `ubicaciones`) y la decisión coordenadas/barrio (`docs/normalizacion_3fn.md`); ▶ en `psql`: Q08 (CTE + `RANK`), Q24 (acumulado con `SUM() OVER`) y Q26 (`NTILE`, `PERCENT_RANK`, `LAG` entre años); particiones (Q21) | 3 |
| 17–20 | 4. MongoDB | Un documento de lectura de aire frente a uno de tráfico (esquema flexible); índices 2dsphere y compuestos; ▶ alertas a 3 km de la Puerta del Sol (`$geoNear`) | 1, 2 |
| 20–28 | 5. Hadoop / HDFS / Hive | ▶ UI NameNode: 3 DataNodes, bloques, capacidad; ▶ `.\hadoop.ps1 demo` (mkdir, put, ls, cat, get, rm); capas raw/landing/processed/analytics; ▶ `fsck` de un mes: bloques de 128 MB y sus 2 réplicas en DataNodes distintos; ▶ **tolerancia a fallos** (comandos en la sección 2.1); ▶ dashboard → **Hadoop y Hive**: temperatura promedio y eventos por zona (Parquet, 2 s); mostrar el resultado guardado de mediciones por sensor (CSV completo, minutos) en `docs/evidencias/hive.txt` | 4 |
| 28–35 | 6. Spark | Cómo corre sobre YARN (driver + 3 executors, UI `localhost:8088`); ETL al Data Lake (CSV → Parquet); un fragmento de código con DataFrames y otro con Spark SQL (`spark/jobs/analisis.py`); dashboard → **Análisis Spark**: correlación (y la forma de U del consumo en Energía), anomalías por z-score, ranking de zonas, comparación entre años; tiempos en **Ejecuciones** | 5 |
| 35–42 | 7. Dashboard | ▶ **Resumen**: 4 tecnologías + KPIs de movilidad, ambiente, energía e IoT → cambiar período y distrito y mostrar que cambian KPIs, series y mapa → **Movilidad** (perfil horario laborable/fin de semana) → **Ambiente** (umbrales legales) → **Sensores IoT** (tabla de detalle, descarga CSV) → botón *Actualizar datos* | 2, 6 |
| 42–45 | 8. Comparación experimental y conclusiones | Dashboard → **Comparación**: E1 (índices), E2 (preagregación), E3 (CSV frente a Parquet, Hive frente a Spark), almacenamiento; las cinco conclusiones; limitaciones (una sola máquina, Hive en Tez local) | 1 |
| 45–60 | Preguntas | Sección 3 | 7 |

Mensaje central: **cada dato vive en la tecnología que mejor se adapta a su estructura, volumen y forma de
procesarse, y Spark las conecta.**

### 2.1 Demostración de tolerancia a fallos (probada: ~10 s)

Con replicación 2 y 3 DataNodes, si se detiene uno, cada bloque conserva al menos una réplica viva.

```powershell
docker exec smartcity-namenode hdfs fsck /smartcity/landing/trafico_csv/anio=2025/mes=06/trafico_2025_06.csv -files -blocks -locations
#   cada bloque aparece en 2 DataNodes distintos
docker stop smartcity-datanode2
docker exec smartcity-namenode bash -c "hdfs dfs -D dfs.client.socket-timeout=5000 -get /smartcity/landing/trafico_csv/anio=2025/mes=06/trafico_2025_06.csv /tmp/junio.csv && wc -l /tmp/junio.csv && rm /tmp/junio.csv"
#   aparece un WARN (intentó el nodo caído) y aun así se leen las 13 004 399 líneas desde las otras réplicas
docker start smartcity-datanode2
```

- `-D dfs.client.socket-timeout=5000` es importante: sin él, el cliente espera **60 s** al nodo caído
  antes de pasar a otra réplica, porque un contenedor detenido no rechaza la conexión, no contesta.
- El NameNode **no** marca el nodo como muerto al instante. En `hdfs dfsadmin -report` se ve que su
  *Last contact* deja de avanzar. Lo declara muerto tras unos 10 minutos sin *heartbeat* y entonces
  vuelve a replicar sus bloques en los nodos vivos.
- Se probó el 01/12/2026: lectura completa en 8,4 s con un DataNode caído, mismas 13 004 398 filas de
  datos, y `fsck` en estado HEALTHY al volver a arrancar el nodo.

## 3. Preguntas probables

### Comparación tecnológica

- **¿Por qué no todo en PostgreSQL?** El histórico de tráfico (314 M filas, 17,4 GB) solo se lee en lote. En
  PostgreSQL necesitaría índices de varias veces su tamaño y no ganaría consultas útiles; en HDFS se reparte
  y replica entre nodos. Las lecturas IoT tienen variables distintas por estación: en tablas serían
  decenas de columnas nulas o un modelo EAV difícil de consultar.
- **¿Por qué no todo en MongoDB?** Los maestros y el transporte necesitan integridad referencial (FK) y
  joins. Además, en E2 la agregación global sobre 2,1 M documentos tarda 98 veces más que PostgreSQL sobre
  los resúmenes diarios.
- **¿Qué aporta Spark si ya está Hive?** Procesa en memoria y distribuye entre 3 executors de YARN: sobre
  el mismo CSV de 314 M registros, Spark tarda 185 s y Hive 28,4 min, 9 veces más (E3). Además, lee MongoDB y PostgreSQL en el mismo trabajo, y
  Hive no.
- **¿Por qué Spark y Hive tardan entre medio segundo y un segundo largo en una consulta de una fila (E1)?** No tienen índices:
  abren archivos aunque la poda de particiones descarte casi todos, y Spark además planifica y envía
  tareas a YARN. Es un costo fijo que domina en consultas pequeñas (una ejecución de Spark llegó a 2,2 s) y que se
  amortiza con volumen (E2 y E3).
- **¿Los resultados son comparables?** Sí: cada ejecución guarda su resultado y las cuatro tecnologías dan
  el mismo valor (por ejemplo, 82,583 µg/m³ en E1 y 351,64 veh/h en E3).

### PostgreSQL

- **¿Dónde están las CTE y las funciones de ventana?** En `03_consultas.sql`: CTE en Q08, Q13, Q14, Q15 y
  Q19, y `RANK() OVER` (con `PARTITION BY` en Q14) en Q05, Q08, Q13 y Q14. La carga (`02_carga.sql`) usa
  ventanas para elegir la versión vigente del historial de la EMT, y el dashboard calcula una media
  móvil con `AVG() OVER (ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)`.
- **¿Está en 3FN?** Sí, y también en FNBC: todo determinante es clave candidata. La categoría vive en
  `tipos_sensor` y el distrito en `ubicaciones` para evitar dependencias transitivas.
- **¿Las coordenadas y el barrio del sensor no son redundantes?** No. El barrio se asigna con la
  geometría oficial de los barrios, que no está en la base, y con una regla de tolerancia en el límite
  municipal: es un hecho independiente, no una función de las coordenadas.
- **¿Para qué las particiones?** Para la poda por año en `mediciones_diarias` y `demanda_ruta`: las
  consultas con rango de fechas solo leen la partición necesaria (Q22, `EXPLAIN`).

### Hadoop

- **¿Cuántos nodos?** 1 NameNode y 3 DataNodes con replicación 2, más YARN con 3 NodeManagers. La rúbrica
  pide al menos 2.
- **¿Qué pasa si se cae un DataNode?** Cada bloque tiene 2 copias en nodos distintos: el NameNode lo
  detecta por los *heartbeats*, sigue sirviendo desde la otra copia y vuelve a replicar el bloque en un
  nodo vivo. Se puede demostrar con `docker stop smartcity-datanode2` y `hdfs fsck`.
- **¿Por qué bloques de 128 MB?** Cada mes (~800 MB) son 6 bloques, y `.\hadoop.ps1 demo` los muestra con sus réplicas. Bloques grandes reducen los
  metadatos en el NameNode y favorecen las lecturas secuenciales largas.
- **¿Qué son raw, landing, processed y analytics?** Son las capas del Data Lake:
  - `raw`: archivos originales sin tocar.
  - `landing`: CSV descomprimidos y particionados para Hive.
  - `processed`: Parquet limpio escrito por Spark.
  - `analytics`: resultados de los análisis.
- **¿Hive usa YARN?** No en esta configuración. Hive 4 ya no usa MapReduce: compila a Tez, y la imagen
  oficial lo ejecuta en modo local dentro de HiveServer2, leyendo los bloques de HDFS. Distribuir Tez
  necesitaría más memoria que los 8 GB disponibles.
- **¿Tabla externa?** Hive solo guarda el esquema (metastore); los datos siguen en HDFS. Borrar la tabla no
  borra los archivos.

### Spark

- **¿DataFrames o SQL?** Ambos. Por ejemplo, el ranking de zonas está en Spark SQL (CTE, `RANK`, `NTILE`)
  y la correlación usa la API de DataFrames (`pivot` + `corr`).
- **¿Cómo detectan anomalías?** Con un z-score por sensor y variable, calculado con funciones de ventana:
  un día es anómalo si |z| ≥ 3 y el sensor tiene al menos 30 días de historia.
- **¿Por qué la correlación entre consumo y temperatura es baja?** La relación tiene forma de U
  (calefacción y climatización) y Pearson solo mide relaciones lineales. Se ve en la página de Energía.
- **¿Por qué no usan UDF de Python?** Así todo corre en la JVM de los executors: es más rápido y los
  NodeManagers no necesitan Python.
- **¿Cómo cabe en 8 GB?** Con 3 executors de 512 MB que derraman a disco (*spill*) lo que no cabe, la caché
  de MongoDB limitada a 1 GB y Hive detenido mientras corre Spark.

### Dashboard

- **¿Consulta en vivo?** Sí: PostgreSQL y MongoDB con caché de 10 minutos (el botón *Actualizar* la
  vacía), HDFS y YARN por REST y Hive bajo demanda. Spark no se ejecuta en vivo: sus resultados se guardan
  en PostgreSQL.
- **¿Los filtros son seguros?** Se pasan como parámetros del driver (`%(zonas)s`, `$match`), nunca
  concatenados en el texto de la consulta.
- **¿Los datos son reales?** Sí, excepto el consumo eléctrico, que es sintético porque no hay dato
  abierto, y así se indica en el dashboard.

## 4. Plan B

| Si falla… | Hacer |
|---|---|
| El clúster Hadoop no arranca | Mostrar `docs/evidencias/hdfs.txt` y `hive.txt`; el resto del dashboard funciona sin el clúster |
| Hive tarda o falla | Usar las preguntas sobre Parquet (2 s) o `docs/evidencias/hive.txt` |
| Los mapas no cargan (sin internet) | Las tablas de cada página tienen los mismos datos |
| Docker se queda sin memoria | `.\hadoop.ps1 stop` y seguir con PostgreSQL, MongoDB y el dashboard |
