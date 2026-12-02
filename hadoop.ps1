param(
    [ValidateSet('up','prepare','load','load-trafico','hive-init','hive-query','demo','evidencias','spark-build','spark','status','stop','reset')]
    [string]$Action = 'status',
    [int]$LimitMonths = 0,
    # spark: trabajo a ejecutar (todo, etl_lecturas, etl_trafico, mediciones_diarias, analisis)
    [string]$Job = 'todo',
    # spark: argumentos extra del trabajo, p. ej. -JobArgs '--desde 2025-01 --hasta 2025-03'
    [string]$JobArgs = ''
)

$Compose = @('-f','docker-compose.yml','-f','docker-compose.hadoop.yml','--profile','hadoop')

function DC { docker compose @Compose @args }

switch ($Action) {
    'up' {
        DC build namenode
        DC up -d namenode datanode1 datanode2 datanode3 resourcemanager nodemanager1 nodemanager2 nodemanager3
        DC exec namenode /opt/smartcity/init-hdfs.sh
        DC up -d hiveserver2
    }
    'prepare' {
        if ($LimitMonths -gt 0) {
            python hadoop/scripts/preparar-trafico-hadoop.py --limite-meses $LimitMonths
        } else {
            python hadoop/scripts/preparar-trafico-hadoop.py
        }
    }
    'load' {
        DC exec namenode /opt/smartcity/cargar-hdfs.sh
    }
    'load-trafico' {
        # Descomprime cada ZIP en memoria y lo envía directo a HDFS (sin CSV locales).
        if ($LimitMonths -gt 0) {
            python hadoop/scripts/preparar-trafico-hadoop.py --hdfs --limite-meses $LimitMonths
        } else {
            python hadoop/scripts/preparar-trafico-hadoop.py --hdfs
        }
    }
    'hive-init' {
        DC exec hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/default' -f /opt/smartcity/hive/01_esquema_hive.sql
    }
    'hive-query' {
        DC exec hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/smartcity' -f /opt/smartcity/hive/02_consultas_hive.sql
    }
    'demo' {
        # Se copia en cada ejecución: los cambios al script no requieren reconstruir la imagen.
        docker cp hadoop/scripts/demo-hdfs.sh smartcity-namenode:/tmp/demo-hdfs.sh
        DC exec -T namenode bash /tmp/demo-hdfs.sh
    }
    'evidencias' {
        # Evidencia textual de HDFS/YARN y de Hive en docs/evidencias/ (Hive tarda varios minutos).
        New-Item -ItemType Directory -Force docs/evidencias | Out-Null
        docker cp hadoop/scripts/evidencias-hdfs.sh smartcity-namenode:/tmp/evidencias-hdfs.sh
        docker cp hadoop/scripts/demo-hdfs.sh smartcity-namenode:/tmp/demo-hdfs.sh
        DC exec -T namenode bash /tmp/evidencias-hdfs.sh | Out-File -Encoding utf8 docs/evidencias/hdfs.txt
        DC up -d --wait hiveserver2
        DC exec -T hiveserver2 beeline -u 'jdbc:hive2://localhost:10000/smartcity' --silent=true -f /opt/smartcity/hive/04_evidencias_hive.sql | Out-File -Encoding utf8 docs/evidencias/hive.txt
        Write-Host 'Evidencias en docs/evidencias/ (hdfs.txt, hive.txt)'
    }
    'spark-build' {
        DC build namenode
        DC build spark
    }
    'spark' {
        # Libera ~2 GB de RAM para los executors: Hive no participa en los trabajos de Spark.
        DC stop hiveserver2
        $extra = @()
        if ($JobArgs) { $extra = $JobArgs -split '\s+' }
        DC run --rm --service-ports spark $Job @extra
    }
    'status' {
        DC ps
        DC exec namenode hdfs dfsadmin -report
        DC exec resourcemanager yarn node -list
        DC exec namenode hdfs dfs -du -h /smartcity
    }
    'stop' {
        DC stop hiveserver2 nodemanager1 nodemanager2 nodemanager3 resourcemanager datanode1 datanode2 datanode3 namenode
    }
    'reset' {
        Write-Host 'ATENCION: se eliminaran los volumenes HDFS/Hive de esta fase.' -ForegroundColor Yellow
        DC stop hiveserver2 nodemanager1 nodemanager2 nodemanager3 resourcemanager datanode1 datanode2 datanode3 namenode
        docker rm -f smartcity-hive smartcity-nodemanager1 smartcity-nodemanager2 smartcity-nodemanager3 smartcity-resourcemanager smartcity-datanode1 smartcity-datanode2 smartcity-datanode3 smartcity-namenode 2>$null
        docker volume rm -f smartcity_hadoop_namenode smartcity_hadoop_datanode1 smartcity_hadoop_datanode2 smartcity_hadoop_datanode3 smartcity_hadoop_nm1_local smartcity_hadoop_nm1_logs smartcity_hadoop_nm2_local smartcity_hadoop_nm2_logs smartcity_hadoop_nm3_local smartcity_hadoop_nm3_logs smartcity_hive_data
    }
}
