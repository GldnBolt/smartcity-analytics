#!/usr/bin/env bash
set -euo pipefail

echo "[HDFS] Esperando al NameNode..."
for i in $(seq 1 90); do
  if hdfs dfs -ls / >/dev/null 2>&1; then
    break
  fi
  if [ "$i" -eq 90 ]; then
    echo "ERROR: HDFS no respondió después de 180 segundos." >&2
    exit 1
  fi
  sleep 2
done

# Directorios del Data Lake.
hdfs dfs -mkdir -p \
  /tmp \
  /user/hive/warehouse \
  /smartcity/raw/manifiestos \
  /smartcity/raw/trafico_zip \
  /smartcity/raw/aire \
  /smartcity/raw/meteo \
  /smartcity/raw/ruido \
  /smartcity/raw/incidentes \
  /smartcity/raw/parking \
  /smartcity/raw/transporte \
  /smartcity/landing/trafico_csv \
  /smartcity/processed \
  /smartcity/analytics

hdfs dfs -chmod 1777 /tmp
hdfs dfs -chmod -R 777 /user/hive
hdfs dfs -chmod -R 775 /smartcity

echo "[HDFS] Estructura creada:"
hdfs dfs -ls -R /smartcity | head -80
