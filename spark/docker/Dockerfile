# Cliente Spark (driver) para enviar trabajos al clúster YARN del proyecto.
#
# Parte de la MISMA imagen que los nodos Hadoop (CentOS 7 + Java 8 + Hadoop 3.4.1): así el driver
# y los executors que YARN levanta en los NodeManagers usan la misma JVM, y el contenedor trae
# el cliente `hdfs` y la configuración del clúster.
#
# La imagen de Hadoop no trae Python: se agrega un Python autocontenido (python-build-standalone,
# compatible con glibc 2.17) y PySpark desde PyPI, que incluye spark-submit y los jars de Spark.
# Los executors NO necesitan Python porque los trabajos solo usan DataFrames y Spark SQL (sin UDF
# de Python): todo el cálculo se ejecuta dentro de la JVM.
#
# Construir (requiere la imagen smartcity-hadoop:3.4.1):  .\hadoop.ps1 spark-build
FROM smartcity-hadoop:3.4.1

USER root

ARG PYTHON_VERSION=3.11.10
ARG PBS_RELEASE=20241016
ARG SPARK_VERSION=3.5.5
ARG TARGETARCH=amd64
# Conectores que Spark necesita: JDBC de PostgreSQL y el conector oficial de MongoDB.
ARG PAQUETES=org.postgresql:postgresql:42.7.4,org.mongodb.spark:mongo-spark-connector_2.12:10.4.1

RUN arch=$([ "$TARGETARCH" = "arm64" ] && echo aarch64 || echo x86_64) \
    && curl -fsSL "https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/cpython-${PYTHON_VERSION}+${PBS_RELEASE}-${arch}-unknown-linux-gnu-install_only.tar.gz" \
       | tar -xz -C /opt \
    && /opt/python/bin/python3 -m pip install --no-cache-dir --disable-pip-version-check "pyspark==${SPARK_VERSION}"

ENV SPARK_VERSION=${SPARK_VERSION} \
    SPARK_HOME=/opt/python/lib/python3.11/site-packages/pyspark \
    PYSPARK_PYTHON=/opt/python/bin/python3 \
    PYSPARK_DRIVER_PYTHON=/opt/python/bin/python3 \
    SPARK_CONF_DIR=/opt/smartcity/spark/conf \
    HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop \
    YARN_CONF_DIR=/opt/hadoop/etc/hadoop
ENV PATH=/opt/python/bin:${SPARK_HOME}/bin:${PATH}

# Descarga los conectores con sus dependencias (Ivy) y los deja junto a los jars de Spark: así
# quedan en el classpath del driver y se distribuyen a los executors sin descargar nada en la
# defensa.
RUN python3 -c "from pyspark.sql import SparkSession as S; S.builder.master('local[1]').config('spark.jars.packages','${PAQUETES}').config('spark.jars.ivy','/tmp/ivy').getOrCreate().stop()" \
    && cp /tmp/ivy/jars/*.jar "${SPARK_HOME}/jars/" \
    && rm -rf /tmp/ivy /tmp/spark-* \
    && ls "${SPARK_HOME}/jars" | grep -E "postgresql|mongo|bson"

USER hadoop
WORKDIR /opt/smartcity/spark
