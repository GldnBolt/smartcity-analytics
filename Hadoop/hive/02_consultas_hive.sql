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
SELECT anio, mes,
       ROUND(AVG(CASE WHEN CAST(vmed AS DOUBLE) > 0 THEN CAST(vmed AS DOUBLE) END), 2) AS velocidad_m30_kmh
FROM trafico_historico
WHERE UPPER(tipo_elem) LIKE '%M30%'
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

-- H10. Evidencia del plan de ejecución para la defensa.
EXPLAIN
SELECT anio, mes, AVG(CAST(intensidad AS DOUBLE))
FROM trafico_historico
WHERE anio = 2025 AND CAST(intensidad AS DOUBLE) >= 0
GROUP BY anio, mes;
