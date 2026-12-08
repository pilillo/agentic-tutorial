package org.example.logtriage;

/**
 * One log event entering the agent. {@code source} is the Flink key (component/host): all records
 * with the same source share the agent's short-term memory (keyed state).
 *
 * <p>TODO(user): extend with the fields your log source provides (timestamp, level, template id,
 * ...). Only {@code source} is required by the framework wiring, as the key selector.
 *
 * <p>Flink POJO: public no-arg constructor and getters/setters.
 */
public class LogRecord {
    private String source;
    private String message;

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

    @Override
    public String toString() {
        return "LogRecord{source='" + source + "', message='" + message + "'}";
    }
}
