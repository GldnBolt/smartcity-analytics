#!/usr/bin/env bash
set -euo pipefail

if [ ! -f /hadoop/dfs/name/current/VERSION ]; then
  echo "[HDFS] Formateando NameNode por primera vez..."
  hdfs namenode -format -force -nonInteractive -clusterId smartcity-hdfs
fi

exec hdfs namenode
