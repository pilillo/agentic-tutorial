package org.example.logtriage;

import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.InputStream;
import java.io.RandomAccessFile;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

/**
 * Local stand-ins for the systems a real triage agent talks to: the Java twin of
 * python/src/log_triage/backends.py. The known-issue catalogue is a classpath resource; the
 * incident store is a JSON-lines file ({@code LOG_TRIAGE_INCIDENTS}, default
 * out/incidents.jsonl) with one incident per idempotency key.
 */
public final class Backends {
    private Backends() {}

    private static final ObjectMapper MAPPER = new ObjectMapper();

    static Path incidentsFile() {
        String configured = System.getenv("LOG_TRIAGE_INCIDENTS");
        return Path.of(configured != null ? configured : "out/incidents.jsonl");
    }

    /** Never throws: a failure becomes an explicit status the agent's rules can act on. */
    @SuppressWarnings("unchecked")
    public static String lookupKnownIssue(String source, String description) {
        try (InputStream in = Backends.class.getResourceAsStream("/known_issues.json")) {
            List<Map<String, Object>> issues = MAPPER.readValue(in, List.class);
            String text = description == null ? "" : description.toLowerCase(Locale.ROOT);
            for (Map<String, Object> issue : issues) {
                List<String> sources = (List<String>) issue.get("sources");
                List<String> keywords = (List<String>) issue.get("keywords");
                if (sources.contains(source) && keywords.stream().anyMatch(text::contains)) {
                    return MAPPER.writeValueAsString(
                            Map.of("status", "found", "id", issue.get("id"), "summary", issue.get("summary")));
                }
            }
            return "{\"status\": \"not_found\"}";
        } catch (Exception e) {
            return "{\"status\": \"unavailable\"}";
        }
    }

    @SuppressWarnings("unchecked")
    public static String findIncident(String idempotencyKey) throws Exception {
        Path file = incidentsFile();
        if (!Files.exists(file)) {
            return null;
        }
        for (String line : Files.readAllLines(file, StandardCharsets.UTF_8)) {
            if (line.isBlank()) {
                continue;
            }
            Map<String, Object> incident = MAPPER.readValue(line, Map.class);
            if (idempotencyKey.equals(incident.get("idempotency_key"))) {
                return (String) incident.get("id");
            }
        }
        return null;
    }

    /** Create an incident, or return the existing one for this idempotency key. */
    public static String openIncident(String idempotencyKey, String source, String summary) throws Exception {
        Path file = incidentsFile();
        if (file.getParent() != null) {
            Files.createDirectories(file.getParent());
        }
        try (RandomAccessFile raf = new RandomAccessFile(file.toFile(), "rw");
                FileLock ignored = raf.getChannel().lock()) {
            String existing = findIncident(idempotencyKey);
            if (existing != null) {
                return existing;
            }
            Map<String, Object> incident = new LinkedHashMap<>();
            incident.put("id", "INC-" + UUID.randomUUID().toString().substring(0, 8));
            incident.put("idempotency_key", idempotencyKey);
            incident.put("source", source);
            incident.put("summary", summary.length() > 300 ? summary.substring(0, 300) : summary);
            raf.seek(raf.length());
            raf.write((MAPPER.writeValueAsString(incident) + "\n").getBytes(StandardCharsets.UTF_8));
            return (String) incident.get("id");
        }
    }
}
