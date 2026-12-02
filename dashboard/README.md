# Dashboard integrado — Streamlit

Interfaz analítica que consulta las cuatro tecnologías del proyecto.

```powershell
docker compose --profile dashboard up -d --build dashboard    # http://localhost:8501
```

Necesita PostgreSQL y MongoDB cargados (`.\cargar_todo.ps1`). Para las páginas de Spark, los
resultados del pipeline (`.\hadoop.ps1 spark`). La página de Hadoop y Hive necesita el clúster
encendido (`.\hadoop.ps1 up`); si está apagado, esa página lo indica y el resto sigue funcionando.

## Páginas

| Página | Contenido | Tecnologías |
|---|---|---|
| Resumen | Estado de las 4 tecnologías, KPIs de movilidad, ambiente, energía e IoT, donas por tipo de sensor, mapa de sensores | PostgreSQL, MongoDB, HDFS, Spark |
| Consultas obligatorias | Selector de tecnología para ejecutar las consultas obligatorias, con su código y descarga CSV | PostgreSQL, MongoDB, Hive, Spark |
| Movilidad | Intensidad diaria, perfil horario del histórico, demanda EMT por hora y por línea, incidentes de Calle 30 | PostgreSQL, MongoDB, Spark |
| Ambiente | Serie diaria con umbrales legales, mapa por estación, media por distrito, alertas | PostgreSQL, MongoDB |
| Energía | Perfil horario, consumo por distrito, serie diaria, consumo vs. temperatura | MongoDB, PostgreSQL, Spark |
| Sensores IoT | Inventario, eventos, sensores más activos, **tabla de detalle** de lecturas (descargable en CSV), eventos críticos | PostgreSQL, MongoDB, Spark |
| Análisis Spark | Los 9 análisis de la rúbrica y los tiempos de ejecución | Spark (vía PostgreSQL `analitica`) |
| Hadoop y Hive | Estado de HDFS (DataNodes, bloques, capas), aplicaciones de YARN y las 5 preguntas de Hive | WebHDFS, YARN REST, HiveServer2 |

**Filtros** (barra lateral, comunes a todas las páginas): período, distritos, tipo de sensor y tipo
de evento. Se aplican como parámetros de las consultas en PostgreSQL (`%(desde)s`, `ANY(%(zonas)s)`,
`ANY(%(tipos)s)`) y MongoDB (`$match` sobre `ts`, `ubicacion.zona`, `tipo`/`tipo_sensor` y
`tipo_evento`). **Actualizar datos** vacía la caché (10 minutos) y vuelve a consultar.

- El tipo de sensor afecta a sensores, lecturas, alertas y a los gráficos de cada dominio; no a la
  demanda de la EMT ni a los incidentes, que no son sensores.
- El tipo de evento afecta a los eventos de MongoDB y a su distribución geográfica calculada por Spark.
- Las consultas de PostgreSQL y de Hive de la página de consultas obligatorias usan sus propias
  condiciones (Hive solo toma el período en la pregunta de comportamiento).

El tema (colores y tipografía) está en [`../.streamlit/config.toml`](../.streamlit/config.toml).

## Estructura

| Archivo | Función |
|---|---|
| [`app.py`](app.py) | Navegación entre páginas y barra lateral |
| [`comun/conexiones.py`](comun/conexiones.py) | Conexión a PostgreSQL, MongoDB, HDFS/YARN (REST) y Hive (PyHive) |
| [`comun/datos.py`](comun/datos.py) | Consultas parametrizadas con caché; reutiliza [`mongodb/consultas.py`](../mongodb/consultas.py) |
| [`comun/filtros.py`](comun/filtros.py) | Filtros globales |
| [`comun/catalogo.py`](comun/catalogo.py) | Catálogo de consultas obligatorias (lee `postgres/sql/03_consultas.sql`) |
| [`comun/periodos.py`](comun/periodos.py) | Períodos que compara la variación de consumo |
| [`comun/estilo.py`](comun/estilo.py) | Paleta validada para daltonismo, estilos, plantilla de Plotly, KPIs |
| [`paginas/`](paginas/) | Una página por tema |

## Notas

- Los mapas usan teselas de OpenStreetMap: necesitan internet en el navegador.
- Las consultas de Hive se ejecutan solo al pulsar el botón: sobre el CSV del histórico tardan
  unos 3 minutos; sobre el Parquet que escribe Spark, 1 o 2 segundos. Hive 4 ejecuta las consultas con
  Tez en modo local dentro de HiveServer2 (no en YARN).
- El consumo eléctrico es sintético (no hay dato abierto) y así se indica en la página de Energía.
