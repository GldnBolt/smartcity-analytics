#!/usr/bin/env bash
set -euo pipefail

DEMO=/smartcity/demo_ce3191
TMP=/tmp/smartcity_hdfs_demo.txt
printf 'SmartCity Analytics\nHDFS demo CE-3191\n' > "$TMP"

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

echo '7) Información de bloques/replicación (evidencia adicional)'
hdfs fsck /smartcity -files -blocks -locations | head -120
