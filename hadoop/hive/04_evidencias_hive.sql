-- Evidencia de Hive para el informe (la ejecuta `.\hadoop.ps1 evidencias`, salida en docs/evidencias/hive.txt).
-- Responde las cinco preguntas de la rúbrica sobre el histórico completo. H01 recorre todo el CSV
-- (17,4 GB, 314 M registros): con los 24 meses tarda varios minutos.
USE smartcity;

SHOW TABLES;
SHOW PARTITIONS trafico_historico;

-- ¿Cuántas mediciones existen por sensor? / ¿Cuál sensor produjo mayor cantidad de datos? (el primero)
SELECT id AS punto_medida, COUNT(*) AS mediciones
FROM trafico_historico
GROUP BY id
ORDER BY mediciones DESC
LIMIT 20;

-- ¿Cuál es la temperatura promedio histórica?
SELECT ROUND(AVG(valor), 2) AS temperatura_promedio, MIN(valor) AS minima, MAX(valor) AS maxima,
       COUNT(*) AS mediciones, COUNT(DISTINCT sensor_id) AS estaciones
FROM lecturas_iot
WHERE tipo = 'clima' AND variable = 'temperatura';

-- ¿Cuál es la cantidad de eventos por zona?
SELECT zona, COUNT(*) AS eventos,
       SUM(CASE WHEN severidad IN ('alta', 'critica') THEN 1 ELSE 0 END) AS graves
FROM eventos_iot
GROUP BY zona
ORDER BY eventos DESC;

-- ¿Cuál es el comportamiento de los sensores durante un período determinado? (enero de 2025, por día)
SELECT SUBSTR(fecha, 1, 10) AS dia, COUNT(*) AS mediciones, COUNT(DISTINCT id) AS sensores_activos,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 1) AS intensidad_media
FROM trafico_historico
WHERE anio = 2025 AND mes = 1
GROUP BY SUBSTR(fecha, 1, 10)
ORDER BY dia;
