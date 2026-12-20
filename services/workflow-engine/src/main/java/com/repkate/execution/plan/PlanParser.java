package com.repkate.execution.plan;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.repkate.execution.plan.model.ConditionalNode;
import com.repkate.execution.plan.model.OnFailure;
import com.repkate.execution.plan.model.Op;
import com.repkate.execution.plan.model.Plan;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * JSON to records. Hand-written rather than annotation-driven because the
 * conditional tree is untagged — {@code {"all": [...]}} and {@code {"ref": ...}} are
 * told apart by their keys — and because an unreadable plan must fail loudly here
 * rather than surface as a null three steps into a run.
 */
public final class PlanParser {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private PlanParser() {}

    /** Thrown when a plan cannot be read. Never recoverable: the run cannot start. */
    public static class PlanFormatException extends RuntimeException {
        public PlanFormatException(String message) {
            super(message);
        }
    }

    public static Plan parse(String json) {
        try {
            return parse(MAPPER.readTree(json));
        } catch (com.fasterxml.jackson.core.JsonProcessingException exception) {
            throw new PlanFormatException("plan is not valid JSON: " + exception.getOriginalMessage());
        }
    }

    public static Plan parse(JsonNode root) {
        String schemaVersion = text(root, "schemaVersion");
        if (!Plan.SCHEMA_VERSION.equals(schemaVersion)) {
            throw new PlanFormatException(
                    "expected schemaVersion " + Plan.SCHEMA_VERSION + ", got " + schemaVersion);
        }
        List<Op> ops = new ArrayList<>();
        for (JsonNode node : root.path("ops")) {
            ops.add(parseOp(node));
        }
        List<Plan.TriggerBinding> triggers = new ArrayList<>();
        for (JsonNode node : root.path("triggers")) {
            String triggerId = text(node, "id");
            if (triggerId != null) {
                triggers.add(new Plan.TriggerBinding(triggerId, textOrDefault(node, "capabilityRef", "")));
            }
        }
        return new Plan(
                schemaVersion,
                text(root, "workflowId"),
                text(root, "versionId"),
                // Absent on every plan published before agents existed, and those are
                // all ordinary workflows.
                textOrDefault(root, "kind", Plan.KIND_WORKFLOW),
                List.copyOf(triggers),
                List.copyOf(ops),
                parseOutputs(root.path("outputs")),
                root.path("strictTypes").asBoolean(true));
    }

    private static Op parseOp(JsonNode node) {
        String id = text(node, "id");
        if (id == null) {
            throw new PlanFormatException("every op needs an id");
        }
        String executor = text(node, "executor");
        if (executor == null) {
            throw new PlanFormatException("op " + id + " has no executor");
        }
        return new Op(
                id,
                text(node, "capabilityRef"),
                textOrDefault(node, "capabilityVersion", "1"),
                executor,
                asMap(node.path("input")),
                parseConditional(node.get("conditional")),
                text(node, "connectionId"),
                parseOnFailure(node.get("onFailure")));
    }

    private static String textOrDefault(JsonNode node, String field, String fallback) {
        String value = text(node, field);
        return value == null ? fallback : value;
    }

    /** Null, or a JSON null, means unconditional. */
    static ConditionalNode parseConditional(JsonNode node) {
        if (node == null || node.isNull() || node.isMissingNode()) {
            return null;
        }
        if (node.has("all")) {
            return new ConditionalNode.All(parseParts(node.get("all")));
        }
        if (node.has("any")) {
            return new ConditionalNode.Any(parseParts(node.get("any")));
        }
        if (node.has("not")) {
            return new ConditionalNode.Not(parseConditional(node.get("not")));
        }
        if (node.has("ref")) {
            return new ConditionalNode.Leaf(node.get("ref").asText(), asValue(node.get("equals")));
        }
        throw new PlanFormatException("unrecognised conditional: " + node);
    }

    private static List<ConditionalNode> parseParts(JsonNode array) {
        List<ConditionalNode> parts = new ArrayList<>();
        for (JsonNode part : array) {
            parts.add(parseConditional(part));
        }
        return List.copyOf(parts);
    }

    private static OnFailure parseOnFailure(JsonNode node) {
        if (node == null || node.isNull() || node.isMissingNode()) {
            return OnFailure.DEFAULT;
        }
        String strategy = node.path("strategy").asText("fail");
        return new OnFailure(
                switch (strategy) {
                    case "skip" -> OnFailure.Strategy.SKIP;
                    case "human_takeover" -> OnFailure.Strategy.HUMAN_TAKEOVER;
                    case "fail" -> OnFailure.Strategy.FAIL;
                    default -> throw new PlanFormatException("unknown on_failure strategy: " + strategy);
                },
                node.path("notify").asBoolean(false));
    }

    private static Map<String, String> parseOutputs(JsonNode node) {
        if (!node.isObject()) {
            return Map.of();
        }
        Map<String, String> outputs = new LinkedHashMap<>();
        node.properties().forEach(entry -> outputs.put(entry.getKey(), entry.getValue().asText()));
        return Map.copyOf(outputs);
    }

    private static String text(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || value.isNull() ? null : value.asText();
    }

    private static Map<String, Object> asMap(JsonNode node) {
        if (!node.isObject()) {
            return Map.of();
        }
        Map<String, Object> map = new LinkedHashMap<>();
        node.properties().forEach(entry -> map.put(entry.getKey(), asValue(entry.getValue())));
        return map;
    }

    /**
     * JSON to plain Java. Integral numbers become Long and fractional ones Double so
     * the whole engine sees two numeric types instead of six — {@link Values} then
     * compares them by value.
     */
    static Object asValue(JsonNode node) {
        if (node == null || node.isNull() || node.isMissingNode()) {
            return null;
        }
        if (node.isObject()) {
            return asMap(node);
        }
        if (node.isArray()) {
            List<Object> items = new ArrayList<>(node.size());
            node.forEach(item -> items.add(asValue(item)));
            return List.copyOf(items);
        }
        if (node.isBoolean()) {
            return node.booleanValue();
        }
        if (node.isIntegralNumber()) {
            return node.longValue();
        }
        if (node.isNumber()) {
            return node.doubleValue();
        }
        return node.asText();
    }
}
