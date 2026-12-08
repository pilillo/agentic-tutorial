# Java-API example. Build context: java/   (see deploy/k8s/up.sh)
FROM maven:3.9.16-eclipse-temurin-17 AS build
WORKDIR /src
COPY pom.xml .
RUN mvn -B -q dependency:go-offline
COPY src ./src
RUN mvn -B -q package

FROM flink:2.3.0-java17
# Every Flink / Flink Agents dependency in pom.xml is `provided`: the runtime comes from
# the Flink Agents distribution JAR in lib/ (it also bundles the Ollama integration).
ADD --chown=flink:flink \
    https://repo1.maven.org/maven2/org/apache/flink/flink-agents-dist-flink-2.3/0.4.0/flink-agents-dist-flink-2.3-0.4.0.jar \
    /opt/flink/lib/
RUN echo "3908e9e0ea823d72c5a273a3a4d7ae7779ab6a6c  /opt/flink/lib/flink-agents-dist-flink-2.3-0.4.0.jar" | sha1sum -c -
# Kafka connector for the Kafka source/sink (not part of the Flink distribution).
ADD --chown=flink:flink \
    https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/5.1.0-2.3/flink-sql-connector-kafka-5.1.0-2.3.jar \
    /opt/flink/lib/
RUN echo "233845d42da533e613f4cb15f759858481cf3bfe  /opt/flink/lib/flink-sql-connector-kafka-5.1.0-2.3.jar" | sha1sum -c -
COPY --from=build --chown=flink:flink /src/target/log-triage-playground-0.1.0.jar /opt/flink/usrlib/
