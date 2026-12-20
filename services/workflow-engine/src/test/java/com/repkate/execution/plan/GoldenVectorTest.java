package com.repkate.execution.plan;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.repkate.execution.plan.model.ConditionalNode;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/**
 * Runs every plan.v1 vector. The backend's compiler runs the same files, so a
 * disagreement between the two implementations shows up here as a failing test
 * rather than in production as a workflow taking the wrong branch.
 *
 * <p>See {@code src/test/resources/plan-v1-vectors/README.md} for why these exist
 * and where they will eventually live.
 */
class GoldenVectorTest {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    @TestFactory
    List<DynamicTest> conditionals() {
        return cases("conditionals.json", node -> {
            RunState state = stateFrom(node.get("state"));
            ConditionalNode conditional = PlanParser.parseConditional(node.get("conditional"));

            assertThat(ConditionalEvaluator.isSatisfied(conditional, state))
                    .isEqualTo(node.get("satisfied").asBoolean());
        });
    }

    @TestFactory
    List<DynamicTest> tokens() {
        return cases("tokens.json", node -> {
            RunState state = stateFrom(node.get("state"));
            @SuppressWarnings("unchecked")
            Map<String, Object> input = (Map<String, Object>) PlanParser.asValue(node.get("input"));

            assertThat(TokenResolver.resolve(input, state))
                    .isEqualTo(PlanParser.asValue(node.get("resolved")));
        });
    }

    @TestFactory
    List<DynamicTest> conditions() {
        return cases("conditions.json", node -> {
            Object left = PlanParser.asValue(node.get("left"));
            Object right = PlanParser.asValue(node.get("right"));
            String operator = node.get("operator").asText();

            if (node.path("error").asBoolean(false)) {
                assertThatThrownBy(() -> ConditionOps.test(left, operator, right, true))
                        .isInstanceOf(ConditionOps.ConditionTypeException.class);
                return;
            }
            assertThat(ConditionOps.test(left, operator, right, true))
                    .isEqualTo(node.get("passed").asBoolean());
        });
    }

    // ── harness ──────────────────────────────────────────────────────────────

    /** One dynamic test per case, named by the case, so a failure names the rule it broke. */
    private static List<DynamicTest> cases(String file, ThrowingCase assertion) {
        JsonNode root = load(file);
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode node : root.get("cases")) {
            tests.add(DynamicTest.dynamicTest(node.get("name").asText(), () -> assertion.run(node)));
        }
        assertThat(tests).as("vectors in %s", file).isNotEmpty();
        return tests;
    }

    private static JsonNode load(String file) {
        try (InputStream stream =
                GoldenVectorTest.class.getResourceAsStream("/plan-v1-vectors/" + file)) {
            if (stream == null) {
                throw new IllegalStateException("missing vector file: " + file);
            }
            return MAPPER.readTree(stream);
        } catch (Exception exception) {
            throw new IllegalStateException("cannot read " + file, exception);
        }
    }

    /** Vector state is written the way it reads at runtime: {inputs: …, steps: {id: {output: …}}}. */
    private static RunState stateFrom(JsonNode node) {
        @SuppressWarnings("unchecked")
        Map<String, Object> parsed = (Map<String, Object>) PlanParser.asValue(node);
        @SuppressWarnings("unchecked")
        Map<String, Object> inputs = (Map<String, Object>) parsed.getOrDefault("inputs", Map.of());

        RunState state = new RunState(inputs);
        @SuppressWarnings("unchecked")
        Map<String, Object> steps = (Map<String, Object>) parsed.getOrDefault("steps", Map.of());
        steps.forEach((opId, wrapper) -> {
            @SuppressWarnings("unchecked")
            Map<String, Object> outputWrapper = (Map<String, Object>) wrapper;
            state.record(opId, outputWrapper.get("output"));
        });
        return state;
    }

    @FunctionalInterface
    private interface ThrowingCase {
        void run(JsonNode node) throws Exception;
    }
}
