CREATE DATABASE IF NOT EXISTS smartcity
COMMENT 'Capa analítica sobre el Data Lake HDFS de SmartCity Analytics';

USE smartcity;

DROP TABLE IF EXISTS trafico_historico;

-- El esquema corresponde al histórico de puntos de medida que ya consume
-- mongodb/importador/fuentes.py en el proyecto.
CREATE EXTERNAL TABLE trafico_historico (
    id                   STRING,
    fecha                STRING,
    tipo_elem            STRING,
    intensidad           STRING,
    ocupacion            STRING,
    carga                STRING,
    vmed                 STRING,
    error                STRING,
    periodo_integracion  STRING
)
PARTITIONED BY (
    anio INT,
    mes  INT
)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES (
    'separatorChar' = ';',
    'quoteChar'     = '"',
    'escapeChar'    = '\\'
)
STORED AS TEXTFILE
LOCATION 'hdfs://namenode:9000/smartcity/landing/trafico_csv'
TBLPROPERTIES (
    'skip.header.line.count'='1',
    'external.table.purge'='false'
);

-- Descubre automáticamente anio=AAAA/mes=MM creados por el preparador.
MSCK REPAIR TABLE trafico_historico;

SHOW PARTITIONS trafico_historico;
DESCRIBE FORMATTED trafico_historico;
