# Checklist de cierre — Fase 4 Hadoop/Hive

## Infraestructura
- [ ] `hadoop.ps1 up` levanta 1 NameNode, 3 DataNodes, ResourceManager, 3 NodeManagers y HiveServer2.
- [ ] NameNode UI (`localhost:9870`) muestra 3 DataNodes vivos.
- [ ] ResourceManager (`localhost:8088`) muestra 3 NodeManagers.
- [ ] `hdfs dfsadmin -report` muestra capacidad y DataNodes.

## HDFS
- [ ] Existe `/smartcity/raw`.
- [ ] Existe `/smartcity/landing/trafico_csv`.
- [ ] Existe `/smartcity/processed`.
- [ ] Existe `/smartcity/analytics`.
- [ ] Los ZIP originales están conservados en RAW.
- [ ] Los CSV mensuales están particionados por `anio` y `mes`.
- [ ] `hdfs fsck` demuestra bloques distribuidos y replicación 2.
- [ ] Se ejecutaron `mkdir`, `put`, `ls`, `cat`, `get` y `rm`.

## Hive
- [ ] Se creó la base `smartcity`.
- [ ] Existe la tabla externa `trafico_historico`.
- [ ] `SHOW PARTITIONS` muestra 2024/2025.
- [ ] Las consultas H01–H10 se ejecutan sin error.
- [ ] Se guardó tiempo/evidencia de `03_benchmark_hive.sql`.

## Evidencia para informe/defensa
- [ ] Captura NameNode UI.
- [ ] Captura ResourceManager UI.
- [ ] Captura `dfsadmin -report`.
- [ ] Captura `fsck ... -blocks -locations`.
- [ ] Captura de estructura HDFS.
- [ ] Captura de una consulta Hive con resultado.
- [ ] Explicación de bloques (128 MB), replicación (2), tolerancia a fallos y escalabilidad.

## Antes de pasar a Spark
- [ ] La ruta `/smartcity/landing/trafico_csv` está estable y no cambiará.
- [ ] Se conocen las columnas del histórico.
- [ ] Se confirmó que los años/meses están particionados correctamente.
