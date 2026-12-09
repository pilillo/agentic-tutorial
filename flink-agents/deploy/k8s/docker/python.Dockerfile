# PyFlink image for the YAML and Python-API examples (one image, two entry points).
# Build context: python/   (see deploy/k8s/up.sh)
FROM flink:2.3.0-java17

USER root
# flink-python must be in lib/ for PyFlink jobs and for Python Actions/Resources.
RUN cp /opt/flink/opt/flink-python-2.3.0.jar /opt/flink/lib/
# Kafka connector for the Kafka source/sink (not part of the Flink distribution).
ADD --chown=flink:flink \
    https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/5.1.0-2.3/flink-sql-connector-kafka-5.1.0-2.3.jar \
    /opt/flink/lib/
RUN echo "233845d42da533e613f4cb15f759858481cf3bfe  /opt/flink/lib/flink-sql-connector-kafka-5.1.0-2.3.jar" | sha1sum -c -

COPY --from=ghcr.io/astral-sh/uv:0.8.15 /uv /usr/local/bin/uv

# Same interpreter as the local playground (.python-version = 3.11.10), installed by uv,
# and the exact dependency set from uv.lock.
# pyproject.toml sets python-preference = "only-system" (uv's standalone CPython makes the
# Pemja JVM die on macOS). The Flink base image has no Python 3.11, so the image allows
# uv's managed build; the Kubernetes runs of all apps use it.
ENV UV_PYTHON_PREFERENCE=managed \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_HTTP_TIMEOUT=300 \
    UV_CONCURRENT_DOWNLOADS=4

WORKDIR /opt/app
COPY .python-version pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# The Flink Agents Python runtime (Pemja, embedded in the Flink JVM) finds packages only
# through PYTHONPATH. Setting it in the image covers both JobManager and TaskManagers.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/opt/venv/lib/python3.11/site-packages

WORKDIR /opt/flink
USER flink
