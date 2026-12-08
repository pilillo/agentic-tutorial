package org.example.logtriage;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.flink.agents.api.AgentsExecutionEnvironment;
import org.apache.flink.agents.api.agents.AgentExecutionOptions;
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
 *   mvn clean compile exec:exec -Dexec.args="--input FILE"       # behaviour run (TODOs filled)
 *   mvn clean compile exec:exec -Dexec.args="--kafka-bootstrap HOST:9092"
 * </pre>
 *
 * <p>Kafka mode reads LogRecord JSON values from {@code --input-topic} (default
 * log-records) and writes results as JSON to {@code --output-topic} (default triage-results).
 * The job is unbounded; while the Action/Tool bodies are skeletons, the first record fails it.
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
        if (inputPath != null) {
            requireFilled();
        }

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(1);
        AgentsExecutionEnvironment agentsEnv =
                AgentsExecutionEnvironment.getExecutionEnvironment(env);
        // Bound concurrent chat requests so a local Ollama server is not overwhelmed.
        agentsEnv.getConfig().set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2);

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
            results.print();
        } else {
            // TODO(user): replace the JSON mapping once emitTriageResult defines the result.
            results.map(r -> MAPPER.writeValueAsString(r))
                    .returns(Types.STRING)
                    .sinkTo(
                            KafkaSink.<String>builder()
                                    .setBootstrapServers(kafkaBootstrap)
                                    .setRecordSerializer(
                                            KafkaRecordSerializationSchema.builder()
                                                    .setTopic(
                                                            arg(
                                                                    args,
                                                                    "--output-topic",
                                                                    "triage-results"))
                                                    .setValueSerializationSchema(
                                                            new SimpleStringSchema())
                                                    .build())
                                    .build());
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

    private static void requireFilled() {
        for (String value :
                new String[] {LogTriageAgent.OLLAMA_ENDPOINT, LogTriageAgent.OLLAMA_MODEL}) {
            if (value.startsWith("TODO_REQUIRED_")) {
                throw new IllegalStateException(
                        "LogTriageAgent still contains TODO_REQUIRED_* placeholders; fill them"
                                + " before running with --input.");
            }
        }
    }
}
