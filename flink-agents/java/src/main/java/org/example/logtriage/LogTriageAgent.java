package org.example.logtriage;

import org.apache.flink.agents.api.Event;
import org.apache.flink.agents.api.EventType;
import org.apache.flink.agents.api.agents.Agent;
import org.apache.flink.agents.api.annotation.Action;
import org.apache.flink.agents.api.annotation.ChatModelConnection;
import org.apache.flink.agents.api.annotation.ChatModelSetup;
import org.apache.flink.agents.api.annotation.Prompt;
import org.apache.flink.agents.api.annotation.Tool;
import org.apache.flink.agents.api.annotation.ToolParam;
import org.apache.flink.agents.api.context.RunnerContext;
import org.apache.flink.agents.api.resource.ResourceDescriptor;
import org.apache.flink.agents.api.resource.ResourceName;

import java.util.List;

/**
 * Log-triage Workflow Agent defined with the direct Java API (Flink Agents 0.4.0).
 *
 * <p>Graph: InputEvent -> triageLog -> ChatRequestEvent("chatModel") -> built-in chat/tool loop
 * (lookupKnownIssue) -> ChatResponseEvent -> emitTriageResult -> OutputEvent. Resource names are
 * the annotated method names.
 */
public class LogTriageAgent extends Agent {

    /** Mandatory Java Ollama connection argument "endpoint" (String), e.g. the server URL. */
    public static final String OLLAMA_ENDPOINT = "TODO_REQUIRED_ENDPOINT";

    /** Mandatory Ollama setup argument "model" (String): a model tag on the server. */
    public static final String OLLAMA_MODEL = "TODO_REQUIRED_MODEL";

    /** TODO(user): triage instructions; {placeholders} must match the promptArgs sent. */
    public static final String TRIAGE_PROMPT_TEXT = "TODO(user): triage prompt";

    @ChatModelConnection
    public static ResourceDescriptor chatModelConnection() {
        // Optional: "requestTimeout" (Integer, seconds).
        return ResourceDescriptor.Builder.newBuilder(ResourceName.ChatModel.OLLAMA_CONNECTION)
                .addInitialArgument("endpoint", OLLAMA_ENDPOINT)
                .build();
    }

    @Prompt
    public static org.apache.flink.agents.api.prompt.Prompt triagePrompt() {
        return org.apache.flink.agents.api.prompt.Prompt.fromText(TRIAGE_PROMPT_TEXT);
    }

    @ChatModelSetup
    public static ResourceDescriptor chatModel() {
        return ResourceDescriptor.Builder.newBuilder(ResourceName.ChatModel.OLLAMA_SETUP)
                .addInitialArgument("connection", "chatModelConnection")
                .addInitialArgument("model", OLLAMA_MODEL)
                .addInitialArgument("prompt", "triagePrompt")
                .addInitialArgument("tools", List.of("lookupKnownIssue"))
                .build();
    }

    @Tool(description = "Look up known issues related to a log event.")
    public static String lookupKnownIssue(
            @ToolParam(name = "request") String request) {
        // TODO(user): define the request/result contract (opaque strings are placeholders),
        // the backing store or service, authentication, and not-found / error behaviour.
        throw new UnsupportedOperationException(
                "TODO(user): connect the known-issue lookup backend");
    }

    /**
     * Starts one run per LogRecord. {@code ((InputEvent) event).getInput()} is a {@link
     * LogRecord}; {@code ctx.getShortTermMemory()} is keyed state for its source. Start the
     * chat/tool loop with {@code ctx.sendEvent(new ChatRequestEvent("chatModel", messages,
     * promptArgs, null))}.
     *
     * <p>TODO(user): per-source state (content, size, eviction), message/promptArgs
     * construction, and malformed-record handling.
     */
    @Action(EventType.InputEvent)
    public static void triageLog(Event event, RunnerContext ctx) throws Exception {
        throw new UnsupportedOperationException(
                "TODO(user): update per-source state and send ChatRequestEvent(\"chatModel\")");
    }

    /**
     * Ends the run. {@code ((ChatResponseEvent) event).getResponse().getText()} holds the model's
     * final answer; {@code ctx.sendEvent(new OutputEvent(result))} produces an output record.
     *
     * <p>TODO(user): result shape, parsing, state write-back, and parse-failure handling.
     */
    @Action(EventType.ChatResponseEvent)
    public static void emitTriageResult(Event event, RunnerContext ctx) throws Exception {
        throw new UnsupportedOperationException(
                "TODO(user): parse the chat response and emit OutputEvent");
    }
}
