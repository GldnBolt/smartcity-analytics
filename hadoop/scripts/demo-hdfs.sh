#!/usr/bin/env bash
set -euo pipefail

DEMO=/smartcity/demo_ce3101
TMP=/tmp/smartcity_hdfs_demo.txt
printf 'SmartCity Analytics\nHDFS demo CE-3101\n' > "$TMP"

# Comandos obligatorios del enunciado.
echo '1) hdfs dfs -mkdir'
hdfs dfs -mkdir -p "$DEMO"

echo '2) hdfs dfs -put'
hdfs dfs -put -f "$TMP" "$DEMO/"

echo '3) hdfs dfs -ls'
hdfs dfs -ls "$DEMO"

echo '4) hdfs dfs -cat'
hdfs dfs -cat "$DEMO/smartcity_hdfs_demo.txt"

echo '5) hdfs dfs -get'
rm -f /tmp/smartcity_hdfs_demo_recuperado.txt
hdfs dfs -get "$DEMO/smartcity_hdfs_demo.txt" /tmp/smartcity_hdfs_demo_recuperado.txt
ls -lh /tmp/smartcity_hdfs_demo_recuperado.txt

echo '6) hdfs dfs -rm'
hdfs dfs -rm "$DEMO/smartcity_hdfs_demo.txt"
hdfs dfs -rmdir "$DEMO"

echo '7) Bloques y réplicas de un mes del histórico (evidencia adicional)'
MES=$(hdfs dfs -ls -R /smartcity/landing/trafico_csv 2>/dev/null | awk '$8 ~ /\.csv$/ {print $8; exit}')
if [ -n "$MES" ]; then
  # Cada bloque de 128 MB y los 2 DataNodes donde vive cada una de sus réplicas.
  hdfs fsck "$MES" -files -blocks -locations 2>/dev/null | grep -E '^/smartcity|blk_|Status' || true
else
  hdfs fsck /smartcity 2>/dev/null | grep -E 'Status|Total blocks|replication' || true
fi
