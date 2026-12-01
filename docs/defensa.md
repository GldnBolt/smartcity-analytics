# Guía para la defensa

Guion, demostración y preguntas probables, ordenados según la rúbrica. Está pensado para **60 minutos**:
unos 45 de presentación con demostración en vivo y 15 de preguntas. Si las preguntas van aparte, los
bloques 3 a 7 pueden extenderse.

## 1. Antes de entrar (30 minutos antes)

Docker tiene 8 GB de RAM: no hay que levantar todo a la vez ni lanzar Spark durante la demo.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # permite ejecutar los .ps1 en esta ventana
docker compose up -d --wait postgres mongo
.\hadoop.ps1 up                                             # HDFS + YARN + Hive (Hive tarda ~1 min)
docker compose --profile dashboard up -d dashboard          # http://localhost:8501
```

Comprobar:

- [ ] Dashboard → **Resumen**: las cuatro tarjetas de tecnología en verde.
- [ ] http://localhost:9870 (NameNode) muestra 3 DataNodes vivos.
- [ ] http://localhost:8088 (YARN) muestra 3 NodeManagers y los trabajos de Spark ya terminados.
- [ ] Dashboard → **Hadoop y Hive**: ejecutar una vez *temperatura promedio* (2 s) para calentar Hive.
- [ ] Abrir en pestañas: el dashboard, la UI del NameNode, la de YARN y una terminal en la carpeta del proyecto.
- [ ] Plan B a mano: `docs/evidencias/` (salidas de HDFS y Hive) y capturas de cada página del dashboard.

**No ejecutar en vivo:** `cargar_todo` ni el pipeline completo de Spark (tardan minutos y compiten por RAM).
Se muestran sus resultados y sus tiempos registrados (`analitica.ejecuciones`).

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
  joins. Además, en E2 la agregación global sobre 2,1 M documentos tarda 89 veces más que PostgreSQL sobre
  los resúmenes diarios.
- **¿Qué aporta Spark si ya está Hive?** Procesa en memoria y distribuye entre 3 executors de YARN: sobre
  el mismo CSV de 314 M registros, Spark tarda 85 s y Hive 24,7 min, 17 veces más (E3). Además, lee MongoDB y PostgreSQL en el mismo trabajo, y
  Hive no.
- **¿Por qué Spark y Hive tardan casi un segundo en una consulta de una fila (E1)?** No tienen índices:
  abren archivos aunque la poda de particiones descarte casi todos, y Spark además planifica y envía
  tareas a YARN. Es un costo fijo que domina en consultas pequeñas (en una corrida fue 3,8 s) y que se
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
- **¿Por qué bloques de 128 MB?** Cada mes (~800 MB) son unos 7 bloques. Bloques grandes reducen los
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
