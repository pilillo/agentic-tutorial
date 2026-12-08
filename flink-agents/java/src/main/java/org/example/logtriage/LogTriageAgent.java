package org.example.logtriage;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.flink.agents.api.Event;
import org.apache.flink.agents.api.EventType;
import org.apache.flink.agents.api.InputEvent;
import org.apache.flink.agents.api.OutputEvent;
import org.apache.flink.agents.api.agents.Agent;
import org.apache.flink.agents.api.annotation.Action;
import org.apache.flink.agents.api.annotation.ChatModelConnection;
import org.apache.flink.agents.api.annotation.ChatModelSetup;
import org.apache.flink.agents.api.annotation.Prompt;
import org.apache.flink.agents.api.annotation.Tool;
import org.apache.flink.agents.api.annotation.ToolParam;
import org.apache.flink.agents.api.chat.messages.ChatMessage;
import org.apache.flink.agents.api.chat.messages.ChatResult;
import org.apache.flink.agents.api.chat.messages.TokenUsage;
import org.apache.flink.agents.api.context.DurableCallable;
import org.apache.flink.agents.api.context.MemoryObject;
import org.apache.flink.agents.api.context.RunnerContext;
import org.apache.flink.agents.api.event.ChatRequestEvent;
import org.apache.flink.agents.api.event.ChatResponseEvent;
import org.apache.flink.agents.api.metrics.FlinkAgentsMetricGroup;
import org.apache.flink.agents.api.resource.ResourceDescriptor;
import org.apache.flink.agents.api.resource.ResourceName;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;

/**
 * Log-triage Workflow Agent defined with the direct Java API (Flink Agents 0.4.0): the same
 * behaviour as the Python examples (python/src/log_triage/actions.py).
 *
 * <p>Graph: InputEvent -> triageLog -> ChatRequestEvent("chatModel") -> built-in chat/tool loop
 * (lookup_known_issue) -> ChatResponseEvent -> emitTriageResult -> OutputEvent. Resource names are
 * the annotated method names; the tool keeps the snake_case name the shared prompt uses.
 *
 * <p>Memory values are stored as JSON strings: plain, checkpoint-stable values, read back with
 * Jackson.
 */
public class LogTriageAgent extends Agent {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    static String env(String name, String fallback) {
        String value = System.getenv(name);
        return value != null && !value.isEmpty() ? value : fallback;
    }

    @ChatModelConnection
    public static ResourceDescriptor chatModelConnection() {
        return ResourceDescriptor.Builder.newBuilder(ResourceName.ChatModel.OLLAMA_CONNECTION)
                .addInitialArgument("endpoint", env("OLLAMA_BASE_URL", "http://localhost:11434"))
                .addInitialArgument(
                        "requestTimeout", Integer.parseInt(env("OLLAMA_REQUEST_TIMEOUT", "120")))
                .build();
    }

    @Prompt
    public static org.apache.flink.agents.api.prompt.Prompt triagePrompt() {
        return org.apache.flink.agents.api.prompt.Prompt.fromText(TriageLogic.TRIAGE_PROMPT);
    }

    @ChatModelSetup
    public static ResourceDescriptor chatModel() {
        return ResourceDescriptor.Builder.newBuilder(ResourceName.ChatModel.OLLAMA_SETUP)
                .addInitialArgument("connection", "chatModelConnection")
                .addInitialArgument("model", env("OLLAMA_MODEL", "qwen3:1.7b"))
                .addInitialArgument("think", Boolean.parseBoolean(env("OLLAMA_THINK", "false")))
                .addInitialArgument("prompt", "triagePrompt")
                .addInitialArgument("tools", List.of("lookup_known_issue"))
                .build();
    }

    @Tool(description = "Look up known issues for a log source.")
    public static String lookup_known_issue(
            @ToolParam(name = "source", description = "The log record's source, e.g. payments-api.")
                    String source,
            @ToolParam(name = "description", description = "A short description of the problem in the record.")
                    String description) {
        return Backends.lookupKnownIssue(source, description);
    }

    // ----- helpers ----------------------------------------------------------------------

    private static Object readJson(MemoryObject memory, String path) throws Exception {
        if (!memory.isExist(path)) {
            return null;
        }
        Object value = memory.get(path).getValue();
        return value == null ? null : MAPPER.readValue((String) value, Object.class);
    }

    private static void writeJson(MemoryObject memory, String path, Object value) throws Exception {
        memory.set(path, MAPPER.writeValueAsString(value));
    }

    private static void count(RunnerContext ctx, String name) {
        FlinkAgentsMetricGroup group = ctx.getActionMetricGroup();
        if (group != null) {
            group.getCounter(name).inc();
        }
    }

    private static String stackTrace(Throwable t) {
        StringWriter out = new StringWriter();
        t.printStackTrace(new PrintWriter(out));
        return out.toString();
    }

    private static void deadLetter(RunnerContext ctx, String stage, String error, Object record) {
        count(ctx, "deadLetters");
        ctx.sendEvent(new OutputEvent(TriageLogic.deadLetterRecord(stage, error, record)));
    }

    /** Write the derived fact to memory, open an incident for alerts, emit the result. */
    private static void finish(RunnerContext ctx, Map<String, Object> record, Map<String, Object> result)
            throws Exception {
        MemoryObject stm = ctx.getShortTermMemory();
        Map<String, Object> history = TriageLogic.loadHistory(readJson(stm, "history"));
        writeJson(stm, "history", TriageLogic.remember(
                history, (String) record.get("ts"), (String) result.get("label"),
                (String) result.get("known_issue_id")));

        if ("alert".equals(result.get("label")) && result.get("known_issue_id") == null) {
            String key = (String) record.get("id");
            result.put("incident_id", ctx.durableExecute(new DurableCallable<String>() {
                @Override
                public String getId() {
                    return "incident:" + key;
                }

                @Override
                public Class<String> getResultClass() {
                    return String.class;
                }

                @Override
                public String call() throws Exception {
                    return Backends.openIncident(
                            key, (String) record.get("source"), (String) record.get("message"));
                }

                @Override
                public Callable<String> reconciler() {
                    return () -> {
                        String existing = Backends.findIncident(key);
                        if (existing == null) {
                            throw new IllegalStateException("no incident for " + key);
                        }
                        return existing;
                    };
                }
            }));
        }
        count(ctx, "label_" + result.get("label"));
        ctx.sendEvent(new OutputEvent(result));
    }

    // ----- actions ------------------------------------------------------------------------

    /** Trigger: input. Decide in code when possible, otherwise ask the model. */
    @Action(EventType.InputEvent)
    public static void triageLog(Event event, RunnerContext ctx) {
        Map<String, Object> record = null;
        try {
            LogRecord log = (LogRecord) InputEvent.fromEvent(event).getInput();
            record = new LinkedHashMap<>();
            record.put("id", TriageLogic.recordId(log));
            record.put("source", log.getSource());
            record.put("message", log.getMessage());
            record.put("ts", TriageLogic.isoTime(log.getTs()));
            writeJson(ctx.getSensoryMemory(), "record", record);

            if (TriageLogic.isCritical(log.getMessage())) {
                TriageLogic.Verdict verdict =
                        TriageLogic.ruleBasedVerdict(log.getMessage(), "critical marker in the record");
                finish(ctx, record, TriageLogic.resultRecord(record, verdict, "alert", "rule", null, null, null));
                return;
            }

            String day = ((String) record.get("ts")).substring(0, 10);
            MemoryObject stm = ctx.getShortTermMemory();
            if (!TriageLogic.withinBudget(readJson(stm, "budget"), day)) {
                TriageLogic.Verdict verdict = TriageLogic.ruleBasedVerdict(
                        log.getMessage(), "daily token budget for this source spent");
                finish(ctx, record, TriageLogic.resultRecord(
                        record, verdict, verdict.label(), "budget", null, null, null));
                return;
            }

            Map<String, Object> history = TriageLogic.loadHistory(readJson(stm, "history"));
            String userText = TriageLogic.buildUserMessage(
                    log.getSource(), log.getMessage(), (String) record.get("ts"),
                    TriageLogic.summariseHistory(history, (String) record.get("ts")));
            ctx.sendEvent(new ChatRequestEvent("chatModel", List.of(ChatMessage.user(userText))));
        } catch (Exception e) {
            deadLetter(ctx, "triage_log", stackTrace(e), record);
        }
    }

    /** Trigger: chat response. Validate the answer, apply the rules, emit the result. */
    @SuppressWarnings("unchecked")
    @Action(EventType.ChatResponseEvent)
    public static void emitTriageResult(Event event, RunnerContext ctx) {
        Map<String, Object> record = null;
        try {
            record = (Map<String, Object>) readJson(ctx.getSensoryMemory(), "record");
            ChatResponseEvent response = ChatResponseEvent.fromEvent(event);
            if (response.isFailed()) {
                deadLetter(ctx, "model", response.getError(), record);
                return;
            }
            ChatResult result = response.getResponse();
            TriageLogic.Verdict verdict;
            try {
                verdict = TriageLogic.parseVerdict(result.getText());
            } catch (IllegalArgumentException e) {
                count(ctx, "parseFailures");
                deadLetter(ctx, "parse", e.getMessage(), record);
                return;
            }
            TokenUsage usage = result.getUsage();
            Long in = usage == null ? null : usage.getPromptTokens();
            Long out = usage == null ? null : usage.getCompletionTokens();
            String day = ((String) record.get("ts")).substring(0, 10);
            MemoryObject stm = ctx.getShortTermMemory();
            writeJson(stm, "budget", TriageLogic.spend(
                    readJson(stm, "budget"), day, (in == null ? 0 : in) + (out == null ? 0 : out)));
            String label = TriageLogic.finalLabel((String) record.get("message"), verdict);
            finish(ctx, record, TriageLogic.resultRecord(
                    record, verdict, label, "model", result.getModel(), in, out));
        } catch (Exception e) {
            deadLetter(ctx, "emit_triage_result", stackTrace(e), record);
        }
    }
}
