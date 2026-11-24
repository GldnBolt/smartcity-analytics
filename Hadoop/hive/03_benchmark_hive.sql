USE smartcity;

-- Consulta elegida para la futura matriz comparativa entre motores.
-- Mantener la misma ventana/semántica al reproducirla en PostgreSQL, MongoDB y Spark.
SELECT anio, mes,
       COUNT(*) AS registros,
       ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 2) AS intensidad_media,
       ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 2) AS carga_media
FROM trafico_historico
WHERE anio = 2025
GROUP BY anio, mes
ORDER BY mes;
