#!/usr/bin/env bash
# Envía los trabajos PySpark al clúster YARN. Se ejecuta dentro del contenedor `spark`:
#
#   .\hadoop.ps1 spark                         # pipeline completo
#   .\hadoop.ps1 spark -Job analisis           # un solo trabajo
#   .\hadoop.ps1 spark -Job etl_trafico -JobArgs "--desde 2025-01 --hasta 2025-03"
#
# Trabajos (en orden):
#   etl_lecturas        MongoDB (lecturas, eventos, alertas, incidentes) -> HDFS /smartcity/processed (Parquet)
#   etl_trafico         HDFS /smartcity/landing/trafico_csv (CSV)        -> HDFS /smartcity/processed (Parquet)
#   mediciones_diarias  HDFS processed/lecturas                          -> PostgreSQL mediciones_diarias
#   analisis            9 análisis de la rúbrica                         -> PostgreSQL esquema analitica + HDFS /smartcity/analytics
#   benchmark           comparación experimental (no forma parte de "todo") -> PostgreSQL analitica.benchmark
set -euo pipefail

DIR=/opt/smartcity/spark
JOBS="$DIR/jobs"
JARS_HDFS="/spark/jars"
MARCA="$JARS_HDFS/_spark-${SPARK_VERSION}"

# Tras arrancar, el NameNode queda en modo seguro (solo lectura) hasta que los DataNodes reportan
# sus bloques; Spark necesita escribir en HDFS, así que se espera a que salga.
hdfs dfsadmin -safemode wait >/dev/null

# Los NodeManagers toman los jars de Spark de HDFS (spark.yarn.jars). Se publican una sola vez
# por versión; si no, Spark subiría ~300 MB en cada envío.
if ! hdfs dfs -test -e "$MARCA"; then
  echo "[spark] Publicando los jars de Spark ${SPARK_VERSION} en HDFS ${JARS_HDFS} (solo la primera vez)..."
  hdfs dfs -rm -r -f "$JARS_HDFS" >/dev/null 2>&1 || true
  hdfs dfs -mkdir -p "$JARS_HDFS"
  hdfs dfs -put -f "$SPARK_HOME"/jars/*.jar "$JARS_HDFS/"
  hdfs dfs -touchz "$MARCA"
fi

# Los executors se conectan de vuelta al driver: se anuncia la IP del contenedor en la red de Docker.
DRIVER_HOST="$(hostname -i | awk '{print $1}')"

ejecutar() {
  local job="$1"; shift
  echo
  echo "================ [spark] $job $* ================"
  local t0=$SECONDS
  spark-submit \
    --name "smartcity-$job" \
    --conf "spark.driver.host=$DRIVER_HOST" \
    --py-files "$JOBS/comun.py" \
    "$JOBS/$job.py" "$@"
  echo "[spark] $job terminó en $((SECONDS - t0)) s"
}

JOB="${1:-todo}"
[ $# -gt 0 ] && shift

case "$JOB" in
  todo)
    ejecutar etl_lecturas
    ejecutar etl_trafico "$@"
    ejecutar mediciones_diarias
    ejecutar analisis
    ;;
  etl_lecturas|etl_trafico|mediciones_diarias|analisis|benchmark)
    ejecutar "$JOB" "$@"
    ;;
  *)
    echo "Uso: submit.sh {todo|etl_lecturas|etl_trafico|mediciones_diarias|analisis|benchmark} [args]" >&2
    exit 2
    ;;
esac
