#!/usr/bin/env bash
# Evidencia textual del clúster HDFS/YARN para el informe y la defensa.
# Se ejecuta dentro del NameNode (lo invoca `.\hadoop.ps1 evidencias`, que guarda la salida en
# docs/evidencias/hdfs.txt).
set -uo pipefail

seccion() { printf '\n==================== %s ====================\n' "$1"; }

seccion "Fecha"
date -u '+%Y-%m-%d %H:%M:%S UTC'

seccion "Configuración: replicación y tamaño de bloque"
echo "dfs.replication = $(hdfs getconf -confKey dfs.replication)"
echo "dfs.blocksize   = $(hdfs getconf -confKey dfs.blocksize) bytes"

seccion "hdfs dfsadmin -report (DataNodes y capacidad)"
hdfs dfsadmin -report 2>/dev/null

seccion "yarn node -list (NodeManagers)"
yarn node -list -all 2>/dev/null

seccion "Estructura del Data Lake (directorios)"
hdfs dfs -ls -R /smartcity 2>/dev/null | grep '^d' | awk '{print $8}'

seccion "hdfs dfs -du -h (tamaño lógico y con réplicas)"
hdfs dfs -du -h /smartcity /smartcity/raw /smartcity/landing /smartcity/processed /smartcity/analytics 2>/dev/null

seccion "hdfs dfs -count -h (directorios, archivos, bytes)"
hdfs dfs -count -h /smartcity/raw /smartcity/landing /smartcity/processed /smartcity/analytics 2>/dev/null

seccion "hdfs fsck: un archivo mensual, bloques y DataNodes donde vive cada réplica"
PRIMERO=$(hdfs dfs -ls -R /smartcity/landing/trafico_csv 2>/dev/null | awk '$8 ~ /\.csv$/ {print $8; exit}')
if [ -n "$PRIMERO" ]; then
  hdfs fsck "$PRIMERO" -files -blocks -locations 2>/dev/null | grep -v '^Connecting'
fi

seccion "hdfs fsck: resumen del histórico completo"
hdfs fsck /smartcity/landing/trafico_csv 2>/dev/null | sed -n '/Status:/,$p'

seccion "Comandos HDFS obligatorios: mkdir, put, ls, cat, get, rm"
/opt/smartcity/demo-hdfs.sh 2>/dev/null | sed '/^7)/,$d'
