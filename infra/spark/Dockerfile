# Official Spark distribution. The Apache archive tarball was truncated mid-download
# on this network, so the image no longer fetches it.
FROM apache/spark:3.5.3-scala2.12-java17-python3-ubuntu

USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates python3-pip \
    && rm -rf /var/lib/apt/lists/*

ENV SPARK_HOME=/opt/spark
ENV PATH="${SPARK_HOME}/bin:${PATH}"
ENV PYTHONPATH=/opt/finlake/src
ENV PYSPARK_PYTHON=python3

# Delta 3.2.1 (Spark 3.5 / Scala 2.12), S3A for MinIO, Postgres JDBC.
ARG MAVEN=https://repo1.maven.org/maven2
RUN curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/delta-spark_2.12-3.2.1.jar ${MAVEN}/io/delta/delta-spark_2.12/3.2.1/delta-spark_2.12-3.2.1.jar \
    && curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/delta-storage-3.2.1.jar ${MAVEN}/io/delta/delta-storage/3.2.1/delta-storage-3.2.1.jar \
    && curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/antlr4-runtime-4.9.3.jar ${MAVEN}/org/antlr/antlr4-runtime/4.9.3/antlr4-runtime-4.9.3.jar \
    && curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/hadoop-aws-3.3.4.jar ${MAVEN}/org/apache/hadoop/hadoop-aws/3.3.4/hadoop-aws-3.3.4.jar \
    && curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/aws-java-sdk-bundle-1.12.262.jar ${MAVEN}/com/amazonaws/aws-java-sdk-bundle/1.12.262/aws-java-sdk-bundle-1.12.262.jar \
    && curl -fL --retry 8 --retry-all-errors --retry-delay 5 -o ${SPARK_HOME}/jars/postgresql-42.7.4.jar ${MAVEN}/org/postgresql/postgresql/42.7.4/postgresql-42.7.4.jar

COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /opt/finlake
ENTRYPOINT ["sleep", "infinity"]
