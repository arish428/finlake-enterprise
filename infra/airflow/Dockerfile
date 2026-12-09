FROM apache/airflow:2.10.4-python3.11

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker.io \
    && rm -rf /var/lib/apt/lists/*
COPY entrypoint.sh /finlake-entrypoint.sh
RUN chmod 755 /finlake-entrypoint.sh
USER root
ENTRYPOINT ["/finlake-entrypoint.sh"]
CMD ["airflow", "webserver"]
