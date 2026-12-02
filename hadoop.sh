#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-status}"
LIMIT="${2:-0}"
DC=(docker compose -f docker-compose.yml -f docker-compose.hadoop.yml --profile hadoop)

case "$ACTION" in
  up)
    "${DC[@]}" build namenode
    "${DC[@]}" up -d namenode datanode1 datanode2 datanode3 resourcemanager nodemanager1 nodemanager2 nodemanager3
    "${DC[@]}" exec namenode /opt/smartcity/init-hdfs.sh
    "${DC[@]}" up -d hiveserver2
    ;;
  prepare)
    if [ "$LIMIT" -gt 0 ]; then python hadoop/scripts/preparar-trafico-hadoop.py --limite-meses "$LIMIT"; else python hadoop/scripts/preparar-trafico-hadoop.py; fi
    ;;
  load) "${DC[@]}" exec namenode /opt/smartcity/cargar-hdfs.sh ;;
  load-trafico)
    if [ "$LIMIT" -gt 0 ]; then python hadoop/scripts/preparar-trafico-hadoop.py --hdfs --limite-meses "$LIMIT"; else python hadoop/scripts/preparar-trafico-hadoop.py --hdfs; fi
    ;;
  hive-init) "${DC[@]}" exec hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/default' -f /opt/smartcity/hive/01_esquema_hive.sql ;;
  hive-query) "${DC[@]}" exec hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/smartcity' -f /opt/smartcity/hive/02_consultas_hive.sql ;;
  demo)
    docker cp hadoop/scripts/demo-hdfs.sh smartcity-namenode:/tmp/demo-hdfs.sh
    "${DC[@]}" exec -T namenode bash /tmp/demo-hdfs.sh
    ;;
  evidencias)
    mkdir -p docs/evidencias
    docker cp hadoop/scripts/evidencias-hdfs.sh smartcity-namenode:/tmp/evidencias-hdfs.sh
    docker cp hadoop/scripts/demo-hdfs.sh smartcity-namenode:/tmp/demo-hdfs.sh
    "${DC[@]}" exec -T namenode bash /tmp/evidencias-hdfs.sh > docs/evidencias/hdfs.txt
    "${DC[@]}" up -d --wait hiveserver2
    "${DC[@]}" exec -T hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/smartcity' --silent=true -f /opt/smartcity/hive/04_evidencias_hive.sql > docs/evidencias/hive.txt
    echo "Evidencias en docs/evidencias/ (hdfs.txt, hive.txt)"
    ;;
  spark-build) "${DC[@]}" build namenode && "${DC[@]}" build spark ;;
  spark)
    # ./hadoop.sh spark [trabajo] [args...]   p. ej. ./hadoop.sh spark etl_trafico --desde 2025-01
    shift
    "${DC[@]}" stop hiveserver2   # libera RAM para los executors
    "${DC[@]}" run --rm --service-ports spark "${@:-todo}"
    ;;
  status)
    "${DC[@]}" ps
    "${DC[@]}" exec namenode hdfs dfsadmin -report
    "${DC[@]}" exec resourcemanager yarn node -list
    "${DC[@]}" exec namenode hdfs dfs -du -h /smartcity
    ;;
  stop) "${DC[@]}" stop hiveserver2 nodemanager1 nodemanager2 nodemanager3 resourcemanager datanode1 datanode2 datanode3 namenode ;;
  reset)
    "${DC[@]}" stop hiveserver2 nodemanager1 nodemanager2 nodemanager3 resourcemanager datanode1 datanode2 datanode3 namenode || true
    docker rm -f smartcity-hive smartcity-nodemanager1 smartcity-nodemanager2 smartcity-nodemanager3 smartcity-resourcemanager smartcity-datanode1 smartcity-datanode2 smartcity-datanode3 smartcity-namenode 2>/dev/null || true
    docker volume rm -f smartcity_hadoop_namenode smartcity_hadoop_datanode1 smartcity_hadoop_datanode2 smartcity_hadoop_datanode3 smartcity_hadoop_nm1_local smartcity_hadoop_nm1_logs smartcity_hadoop_nm2_local smartcity_hadoop_nm2_logs smartcity_hadoop_nm3_local smartcity_hadoop_nm3_logs smartcity_hive_data || true
    ;;
  *) echo "Uso: ./hadoop.sh {up|prepare [meses]|load|load-trafico [meses]|hive-init|hive-query|demo|evidencias|spark-build|spark [trabajo] [args]|status|stop|reset}" >&2; exit 2 ;;
esac
