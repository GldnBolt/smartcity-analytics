# Datos locales de preparación para Hadoop

Esta carpeta se genera a partir de los ZIP históricos de tráfico descargados en `data/raw/madrid/trafico/`.
Los archivos grandes no se versionan en Git.

Estructura esperada después de ejecutar:

```bash
python hadoop/scripts/preparar-trafico-hadoop.py
```

```text
data/hadoop/landing/trafico/
├── anio=2024/
│   ├── mes=01/trafico_2024_01.csv
│   └── ...
├── anio=2025/
│   └── ...
└── _MANIFEST.csv
```

Esta organización usa particiones compatibles con Hive y con la futura lectura de Spark.
