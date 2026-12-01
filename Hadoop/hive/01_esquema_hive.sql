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

-- ---------------------------------------------------------------------------
-- Capa processed (Parquet) que escribe Spark (spark/jobs/etl_lecturas.py).
-- Requiere haber ejecutado: .\hadoop.ps1 spark -Job etl_lecturas
-- Permite responder con Hive las preguntas sobre temperatura y eventos por zona.
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS lecturas_iot;

-- Lecturas de MongoDB en formato largo: una fila por sensor, hora y variable.
CREATE EXTERNAL TABLE lecturas_iot (
    sensor_id  STRING,
    ts         TIMESTAMP,
    zona_id    STRING,
    zona       STRING,
    area       STRING,
    barrio     STRING,
    lon        DOUBLE,
    lat        DOUBLE,
    variable   STRING,
    valor      DOUBLE,
    fecha      DATE,
    mes        INT,
    hora       INT
)
PARTITIONED BY (tipo STRING, anio INT)
STORED AS PARQUET
LOCATION 'hdfs://namenode:9000/smartcity/processed/lecturas';

MSCK REPAIR TABLE lecturas_iot;

DROP TABLE IF EXISTS eventos_iot;

CREATE EXTERNAL TABLE eventos_iot (
    sensor_id    STRING,
    ts           TIMESTAMP,
    tipo_evento  STRING,
    severidad    STRING,
    zona_id      STRING,
    zona         STRING,
    area         STRING,
    barrio       STRING,
    lon          DOUBLE,
    lat          DOUBLE,
    fecha        DATE
)
STORED AS PARQUET
LOCATION 'hdfs://namenode:9000/smartcity/processed/eventos';

SHOW PARTITIONS lecturas_iot;
