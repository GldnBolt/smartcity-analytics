#!/usr/bin/env bash
set -euo pipefail

DATA=/project-data
RAW="$DATA/raw/madrid"
LANDING="$DATA/hadoop/landing/trafico"

if [ ! -f "$RAW/fuentes.json" ]; then
  echo "ERROR: no existe $RAW/fuentes.json. Ejecuta primero la ingesta de datos." >&2
  exit 1
fi

/opt/smartcity/init-hdfs.sh >/dev/null

echo "[HDFS] Cargando manifiesto..."
hdfs dfs -put -f "$RAW/fuentes.json" /smartcity/raw/manifiestos/fuentes.json

put_dir() {
  local local_dir="$1"
  local hdfs_dir="$2"
  if [ -d "$local_dir" ]; then
    echo "[HDFS] $local_dir -> $hdfs_dir"
    hdfs dfs -mkdir -p "$hdfs_dir"
    # Copia los archivos del tema sin fallar si la carpeta está vacía.
    find "$local_dir" -maxdepth 1 -type f -print0 | while IFS= read -r -d '' f; do
      hdfs dfs -put -f "$f" "$hdfs_dir/"
    done
  fi
}

# Capa RAW: conserva archivos exactamente como se descargaron.
put_dir "$RAW/aire" /smartcity/raw/aire
put_dir "$RAW/meteo" /smartcity/raw/meteo
put_dir "$RAW/ruido" /smartcity/raw/ruido
put_dir "$RAW/incidentes" /smartcity/raw/incidentes
put_dir "$RAW/parking" /smartcity/raw/parking
put_dir "$RAW/transporte" /smartcity/raw/transporte

if [ -d "$RAW/trafico" ]; then
  echo "[HDFS] Cargando ZIP/CSV originales de tráfico..."
  find "$RAW/trafico" -maxdepth 1 -type f -print0 | while IFS= read -r -d '' f; do
    hdfs dfs -put -f "$f" /smartcity/raw/trafico_zip/
  done
fi

# Capa LANDING: CSV históricos de tráfico descomprimidos y particionados.
if [ ! -d "$LANDING" ]; then
  # Sin CSV locales: el histórico se carga directo a HDFS con `hadoop.ps1 load-trafico`.
  echo "[HDFS] No hay CSV locales en $LANDING; la capa LANDING se carga con: .\hadoop.ps1 load-trafico"
  hdfs dfs -du -h /smartcity/raw /smartcity/landing
  exit 0
fi

echo "[HDFS] Cargando histórico de tráfico descomprimido..."
hdfs dfs -rm -r -f /smartcity/landing/trafico_csv >/dev/null 2>&1 || true
hdfs dfs -mkdir -p /smartcity/landing/trafico_csv
hdfs dfs -put "$LANDING"/* /smartcity/landing/trafico_csv/

echo "[HDFS] Uso de espacio:"
hdfs dfs -du -h /smartcity/raw /smartcity/landing

echo "[HDFS] Distribución del clúster:"
hdfs dfsadmin -report
