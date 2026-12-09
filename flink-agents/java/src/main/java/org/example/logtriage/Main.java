package org.example.logtriage;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.flink.agents.api.AgentsExecutionEnvironment;
import org.apache.flink.agents.api.agents.AgentExecutionOptions;
import org.apache.flink.agents.api.agents.ShortTermMemoryTtlUpdate;
import org.apache.flink.agents.api.configuration.AgentConfigOptions;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.serialization.SimpleStringSchema;
import org.apache.flink.api.common.typeinfo.TypeInformation;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.api.java.functions.KeySelector;
import org.apache.flink.connector.file.src.FileSource;
import org.apache.flink.connector.file.src.reader.TextLineInputFormat;
import org.apache.flink.connector.kafka.sink.KafkaRecordSerializationSchema;
import org.apache.flink.connector.kafka.sink.KafkaSink;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.core.fs.Path;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;

import java.io.File;
import java.util.Collections;

/**
 * Remote-style Flink job for the Java log-triage agent.
 *
 * <pre>
 *   mvn clean compile exec:exec                                  # deployment-only check
 *   mvn clean compile exec:exec -Dexec.args="--input ../python/sample_records.jsonl"
 *   mvn clean compile exec:exec -Dexec.args="--kafka-bootstrap HOST:9092"
 * </pre>
 *
 * <p>Kafka mode reads LogRecord JSON values from {@code --input-topic} (default
 * log-records) and writes results as JSON to {@code --output-topic} (default triage-results)
 * and failed runs to {@code --dead-letter-topic} (default triage-dead-letter). The job is
 * unbounded.
 */
public class Main {
    private static final ObjectMapper MAPPER =
            new ObjectMapper().configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);

    public static void main(String[] args) throws Exception {
        String inputPath = arg(args, "--input", null);
        String kafkaBootstrap = arg(args, "--kafka-bootstrap", null);
        if (inputPath != null && kafkaBootstrap != null) {
            throw new IllegalArgumentException("Use either --input or --kafka-bootstrap.");
        }

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(1);
        AgentsExecutionEnvironment agentsEnv =
                AgentsExecutionEnvironment.getExecutionEnvironment(env);
        // The same options as python/src/log_triage/config.py (docs/production, pages 1 and 3).
        agentsEnv.getConfig().set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2);
        agentsEnv.getConfig().set(AgentExecutionOptions.MAX_RETRIES, 2);
        agentsEnv.getConfig().set(AgentExecutionOptions.RETRY_WAIT_INTERVAL, 1);
        agentsEnv.getConfig().set(
                AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_MS, 7L * 24 * 3600 * 1000);
        agentsEnv.getConfig().set(
                AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_UPDATE_TYPE,
                ShortTermMemoryTtlUpdate.ON_READ_AND_WRITE);
        // Action state store for durable execution (see python/src/log_triage/config.py).
        String actionStateBootstrap = System.getenv("ACTION_STATE_KAFKA_BOOTSTRAP");
        if (actionStateBootstrap != null && !actionStateBootstrap.isEmpty()) {
            agentsEnv.getConfig().set(AgentConfigOptions.ACTION_STATE_STORE_BACKEND, "kafka");
            agentsEnv.getConfig().set(AgentConfigOptions.KAFKA_BOOTSTRAP_SERVERS, actionStateBootstrap);
            agentsEnv.getConfig().set(
                    AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC, System.getenv("ACTION_STATE_TOPIC"));
            agentsEnv.getConfig().set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_NUM_PARTITIONS, 1);
        }

        DataStream<LogRecord> records =
                kafkaBootstrap != null
                        ? kafkaRecords(
                                env,
                                kafkaBootstrap,
                                arg(args, "--input-topic", "log-records"),
                                arg(args, "--group-id", "log-triage"))
                        : fileRecords(env, inputPath);

        DataStream<Object> results =
                agentsEnv
                        .fromDataStream(
                                records, (KeySelector<LogRecord, String>) LogRecord::getSource)
                        .apply(new LogTriageAgent())
                        .toDataStream();

        if (kafkaBootstrap == null) {
            toJson(results).print();
        } else {
            toJson(results.filter(r -> "result".equals(kind(r))))
                    .sinkTo(kafkaSink(kafkaBootstrap, arg(args, "--output-topic", "triage-results")));
            toJson(results.filter(r -> "dead_letter".equals(kind(r))))
                    .sinkTo(kafkaSink(kafkaBootstrap, arg(args, "--dead-letter-topic", "triage-dead-letter")));
        }
        agentsEnv.execute("log-triage (Java API)");
    }

    private static DataStream<LogRecord> kafkaRecords(
            StreamExecutionEnvironment env, String bootstrap, String topic, String groupId) {
        KafkaSource<String> source =
                KafkaSource.<String>builder()
                        .setBootstrapServers(bootstrap)
                        .setTopics(topic)
                        .setGroupId(groupId)
                        .setStartingOffsets(OffsetsInitializer.earliest())
                        .setValueOnlyDeserializer(new SimpleStringSchema())
                        .build();
        return parse(env.fromSource(source, WatermarkStrategy.noWatermarks(), "log-records"));
    }

    /** Empty bounded source for deployment checks, otherwise a JSON-lines LogRecord file. */
    private static DataStream<LogRecord> fileRecords(
            StreamExecutionEnvironment env, String inputPath) {
        if (inputPath == null) {
            return env.fromCollection(
                    Collections.<LogRecord>emptyList(), TypeInformation.of(LogRecord.class));
        }
        // A URI (e.g. s3://bucket/records.jsonl, needs the matching Flink filesystem plugin)
        // is used as-is; a plain path is resolved locally.
        Path path =
                inputPath.contains("://")
                        ? new Path(inputPath)
                        : new Path(new File(inputPath).getAbsolutePath());
        return parse(
                env.fromSource(
                        FileSource.forRecordStreamFormat(new TextLineInputFormat(), path).build(),
                        WatermarkStrategy.noWatermarks(),
                        "log-records"));
    }

    private static DataStream<LogRecord> parse(DataStream<String> lines) {
        return lines.map(line -> MAPPER.readValue(line, LogRecord.class)).returns(LogRecord.class);
    }

    private static String arg(String[] args, String name, String fallback) {
        for (int i = 0; i < args.length - 1; i++) {
            if (name.equals(args[i])) {
                return args[i + 1];
            }
        }
        return fallback;
    }

    /** Every output is a map with "kind" = "result" or "dead_letter" (see TriageLogic). */
    private static Object kind(Object output) {
        return ((java.util.Map<?, ?>) output).get("kind");
    }

    private static DataStream<String> toJson(DataStream<Object> outputs) {
        return outputs.map(r -> MAPPER.writeValueAsString(r)).returns(Types.STRING);
    }

    private static KafkaSink<String> kafkaSink(String bootstrap, String topic) {
        return KafkaSink.<String>builder()
                .setBootstrapServers(bootstrap)
                .setRecordSerializer(
                        KafkaRecordSerializationSchema.builder()
                                .setTopic(topic)
                                .setValueSerializationSchema(new SimpleStringSchema())
                                .build())
                .build();
    }
}
