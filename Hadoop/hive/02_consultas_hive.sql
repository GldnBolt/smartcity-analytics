USE smartcity;

-- H01. ¿Cuántas mediciones existen por sensor/punto de medida?
SELECT id, COUNT(*) AS mediciones
FROM trafico_historico
GROUP BY id
ORDER BY mediciones DESC
LIMIT 20;

-- H02. ¿Cuál sensor produjo mayor cantidad de datos?
SELECT id, COUNT(*) AS mediciones
FROM trafico_historico
GROUP BY id
ORDER BY mediciones DESC
LIMIT 1;

-- H03. Intensidad histórica promedio por año y mes.
SELECT anio, mes,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 2) AS intensidad_promedio
FROM trafico_historico
GROUP BY anio, mes
ORDER BY anio, mes;

-- H04. Cantidad de periodos con congestión alta (carga >= 80) por tipo de vía.
SELECT tipo_elem, COUNT(*) AS periodos_congestion_alta
FROM trafico_historico
WHERE CAST(carga AS DOUBLE) >= 80
GROUP BY tipo_elem
ORDER BY periodos_congestion_alta DESC;

-- H05. Calidad del dato: errores por mes.
SELECT anio, mes,
       COUNT(*) AS total,
       SUM(CASE WHEN error <> 'N' THEN 1 ELSE 0 END) AS con_error,
       ROUND(100.0 * SUM(CASE WHEN error <> 'N' THEN 1 ELSE 0 END) / COUNT(*), 3) AS pct_error
FROM trafico_historico
GROUP BY anio, mes
ORDER BY anio, mes;

-- H06. Evolución horaria de la intensidad (hora local de Madrid en la fuente).
SELECT CAST(SUBSTR(fecha, 12, 2) AS INT) AS hora,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 2) AS intensidad_promedio,
       ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 2) AS carga_promedio
FROM trafico_historico
GROUP BY CAST(SUBSTR(fecha, 12, 2) AS INT)
ORDER BY hora;

-- H07. Velocidad media histórica en puntos M30 (vmed=0/-1 se trata como no disponible).
-- La M-30 aparece como 'M30' o como 'C30' (Calle 30) según el mes.
SELECT anio, mes,
       ROUND(AVG(CASE WHEN CAST(vmed AS DOUBLE) > 0 THEN CAST(vmed AS DOUBLE) END), 2) AS velocidad_m30_kmh
FROM trafico_historico
WHERE UPPER(tipo_elem) IN ('M30', 'C30')
GROUP BY anio, mes
ORDER BY anio, mes;

-- H08. Comparación histórica anual.
SELECT anio,
       COUNT(*) AS registros,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 2) AS intensidad_promedio,
       ROUND(AVG(CASE WHEN CAST(ocupacion AS DOUBLE) >= 0 THEN CAST(ocupacion AS DOUBLE) END), 2) AS ocupacion_promedio,
       ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 2) AS carga_promedio
FROM trafico_historico
GROUP BY anio
ORDER BY anio;

-- H09. Top de puntos por carga media: identifica puntos persistentemente congestionados.
SELECT id,
       ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 2) AS carga_media,
       COUNT(*) AS periodos
FROM trafico_historico
WHERE CAST(carga AS DOUBLE) >= 0
GROUP BY id
HAVING COUNT(*) >= 1000
ORDER BY carga_media DESC
LIMIT 20;

-- H11. ¿Cuál es la temperatura promedio histórica? (Parquet de Spark en HDFS)
SELECT ROUND(AVG(valor), 2) AS temperatura_promedio,
       MIN(valor) AS minima, MAX(valor) AS maxima,
       COUNT(*) AS mediciones, COUNT(DISTINCT sensor_id) AS estaciones
FROM lecturas_iot
WHERE tipo = 'clima' AND variable = 'temperatura';

-- H11b. Temperatura promedio por año y mes (poda de particiones por tipo).
SELECT anio, mes, ROUND(AVG(valor), 2) AS temperatura_promedio
FROM lecturas_iot
WHERE tipo = 'clima' AND variable = 'temperatura'
GROUP BY anio, mes
ORDER BY anio, mes;

-- H12. ¿Cuál es la cantidad de eventos por zona?
SELECT zona, COUNT(*) AS eventos,
       SUM(CASE WHEN severidad IN ('alta', 'critica') THEN 1 ELSE 0 END) AS graves
FROM eventos_iot
GROUP BY zona
ORDER BY eventos DESC;

-- H13. ¿Cuál es el comportamiento de los sensores durante un período determinado?
-- Ejemplo: enero de 2025, por día. Cambiar el rango según el período que se quiera analizar.
SELECT SUBSTR(fecha, 1, 10) AS dia,
       COUNT(*) AS mediciones,
       COUNT(DISTINCT id) AS sensores_activos,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 1) AS intensidad_media,
       ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 1) AS carga_media
FROM trafico_historico
WHERE anio = 2025 AND mes = 1
GROUP BY SUBSTR(fecha, 1, 10)
ORDER BY dia;

-- H10. Evidencia del plan de ejecución para la defensa.
EXPLAIN
SELECT anio, mes, AVG(CAST(intensidad AS DOUBLE))
FROM trafico_historico
WHERE anio = 2025 AND CAST(intensidad AS DOUBLE) >= 0
GROUP BY anio, mes;
