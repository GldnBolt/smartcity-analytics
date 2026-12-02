"""Catálogo de las consultas obligatorias por tecnología.

No depende de Streamlit ni de ningún cliente de base de datos: solo describe las consultas.
Las de PostgreSQL se leen de postgres/sql/03_consultas.sql, para que la interfaz ejecute
exactamente el mismo SQL que se entrega.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SQL_POSTGRES = Path(__file__).resolve().parents[2] / "postgres" / "sql" / "03_consultas.sql"
_MARCA = re.compile(r"^-- (Q\d{2})\. ", re.MULTILINE)


@dataclass(frozen=True)
class ConsultaSQL:
    codigo: str        # Q01, Q02, ...
    descripcion: str   # comentario que precede a la consulta
    sql: str

    @property
    def titulo(self) -> str:
        primera = re.split(r"(?<=[.;:])\s", self.descripcion, maxsplit=1)[0]
        return f"{self.codigo} · {primera.rstrip('.;:')}"


def consultas_postgres(ruta: Path = SQL_POSTGRES) -> list[ConsultaSQL]:
    """Separa el archivo en bloques '-- Qnn. descripción' + una sentencia SQL."""
    texto = ruta.read_text(encoding="utf-8")
    marcas = list(_MARCA.finditer(texto))
    consultas = []
    for i, marca in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        lineas = texto[marca.end():fin].splitlines()
        comentario = []
        while lineas and (lineas[0].startswith("--") or not comentario):
            comentario.append(lineas.pop(0).removeprefix("--").strip())
        # La sentencia termina en la última línea de código acabada en ';'. Lo que sigue son
        # separadores o notas de la siguiente sección.
        ultima = max(n for n, linea in enumerate(lineas)
                     if not linea.lstrip().startswith("--") and linea.split(" --")[0].rstrip().endswith(";"))
        sql = "\n".join(lineas[:ultima + 1]).strip()
        consultas.append(ConsultaSQL(marca.group(1), " ".join(comentario), sql))
    return consultas


def consultas_hive(anio_mes_desde: int, anio_mes_hasta: int) -> dict[str, str]:
    """Las 5 preguntas de Hadoop. El período (AAAAMM, enteros) solo afecta a la última."""
    desde, hasta = int(anio_mes_desde), int(anio_mes_hasta)
    return {
        "¿Cuántas mediciones existen por sensor?": """
            SELECT id AS punto_medida, COUNT(*) AS mediciones
            FROM trafico_historico GROUP BY id ORDER BY mediciones DESC LIMIT 20""",
        "¿Cuál sensor produjo mayor cantidad de datos?": """
            SELECT id AS punto_medida, tipo_elem, COUNT(*) AS mediciones
            FROM trafico_historico GROUP BY id, tipo_elem ORDER BY mediciones DESC LIMIT 1""",
        "¿Cuál es la temperatura promedio histórica?": """
            SELECT ROUND(AVG(valor), 2) AS temperatura_promedio, MIN(valor) AS minima, MAX(valor) AS maxima,
                   COUNT(*) AS mediciones, COUNT(DISTINCT sensor_id) AS estaciones
            FROM lecturas_iot WHERE tipo = 'clima' AND variable = 'temperatura'""",
        "¿Cuál es la cantidad de eventos por zona?": """
            SELECT zona, COUNT(*) AS eventos,
                   SUM(CASE WHEN severidad IN ('alta', 'critica') THEN 1 ELSE 0 END) AS graves
            FROM eventos_iot GROUP BY zona ORDER BY eventos DESC""",
        "¿Cuál es el comportamiento de los sensores en el período elegido?": f"""
            SELECT anio, mes, COUNT(*) AS mediciones, COUNT(DISTINCT id) AS sensores,
                   ROUND(AVG(CASE WHEN CAST(intensidad AS DOUBLE) >= 0 THEN CAST(intensidad AS DOUBLE) END), 1) AS intensidad_media,
                   ROUND(AVG(CASE WHEN CAST(carga AS DOUBLE) >= 0 THEN CAST(carga AS DOUBLE) END), 1) AS carga_media
            FROM trafico_historico
            WHERE anio * 100 + mes BETWEEN {desde} AND {hasta}
            GROUP BY anio, mes ORDER BY anio, mes""",
    }


# Consultas obligatorias de Spark: (título, tabla de resultados en el esquema analitica).
CONSULTAS_SPARK = [
    ("1. Sensores que generan más información", "sensores_actividad"),
    ("2. Distribución geográfica de eventos", "eventos_zona"),
    ("3. Evolución temporal de indicadores urbanos", "evolucion_mensual"),
    ("4. Correlación entre variables", "correlaciones"),
    ("5. Ranking de zonas con mayor actividad", "ranking_zonas"),
    ("6. Tendencias por período", "tendencias"),
    ("7. Detección de anomalías", "anomalias"),
    ("8. Agrupamiento por categorías", "categorias"),
    ("9. Comparación histórica entre años", "comparacion_anual"),
    ("10. Reporte consolidado de las ejecuciones", "ejecuciones"),
]
