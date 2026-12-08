package org.example.logtriage;

/**
 * One log event entering the agent. {@code source} is the Flink key (component/host): all records
 * with the same source share the agent's short-term memory (keyed state).
 *
 * <p>{@code ts} is when the log line was written (ISO 8601); the agent reasons with it rather
 * than with the processing time. {@code id} is the record's own id, used to deduplicate side
 * effects; without one, a hash of the content is used.
 *
 * <p>Flink POJO: public no-arg constructor and getters/setters.
 */
public class LogRecord {
    private String source;
    private String message;
    private String ts;
    private String id;

    public LogRecord() {}

    public LogRecord(String source, String message) {
        this.source = source;
        this.message = message;
    }

    public String getSource() {
        return source;
    }

    public void setSource(String source) {
        this.source = source;
    }

    public String getMessage() {
        return message;
    }

    public void setMessage(String message) {
        this.message = message;
    }

    public String getTs() {
        return ts;
    }

    public void setTs(String ts) {
        this.ts = ts;
    }

    public String getId() {
        return id;
    }

    public void setId(String id) {
        this.id = id;
    }

    @Override
    public String toString() {
        return "LogRecord{source='" + source + "', message='" + message + "', ts='" + ts + "'}";
    }
}
