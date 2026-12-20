package com.repkate.execution.activities;

import static org.assertj.core.api.Assertions.assertThat;

import com.repkate.execution.clients.BackendPort;
import com.repkate.execution.clients.ExecutorPort;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

/** Routing and the connector-service wire request. */
class ExecutionActivitiesImplTest {

    private final RecordingExecutor connector = new RecordingExecutor("connector");
    private final RecordingExecutor agent = new RecordingExecutor("agent");
    private final ExecutionActivitiesImpl activities =
            new ExecutionActivitiesImpl(connector, agent, new NoopBackend(), (key, payload) -> {}, new com.fasterxml.jackson.databind.ObjectMapper());

    @Test
    void connector_steps_go_to_the_connector_service() {
        activities.executeStep(step("connector", "connector.gmail.send"));

        assertThat(connector.calls).hasSize(1);
        assertThat(connector.calls.getFirst()).isEqualTo(new ExecutorPort.ExecuteRequest(
                "connector.gmail.send", "1", "conn-1", Map.of("to", "a@b.com")));
        assertThat(agent.calls).isEmpty();
    }

    @Test
    void agent_steps_go_to_the_agent_service() {
        activities.executeStep(step("agent", "ai_agent.screening.qualify"));

        assertThat(agent.calls).hasSize(1);
        assertThat(connector.calls).isEmpty();
    }

    @Test
    void transform_steps_ride_the_connector_pool() {
        // Transforms are cheap and stateless; giving them their own service would be
        // a deployment for no reason.
        activities.executeStep(step("connector", "transform.jsonata.apply"));

        assertThat(connector.calls).hasSize(1);
    }

    private static ExecutionActivities.StepRequest step(String executor, String capabilityRef) {
        return new ExecutionActivities.StepRequest(
                "run-1", "send_mail", capabilityRef, "1",
                executor, Map.of("to", "a@b.com"), "conn-1");
    }

    private static final class RecordingExecutor implements ExecutorPort {
        private final String name;
        private final List<ExecutorPort.ExecuteRequest> calls = new ArrayList<>();

        RecordingExecutor(String name) {
            this.name = name;
        }

        @Override
        public Map<String, Object> execute(ExecutorPort.ExecuteRequest request) {
            calls.add(request);
            return Map.of("executedBy", name);
        }

        @Override
        public ExecutorPort.PollPage poll(ExecutorPort.PollRequest request) {
            throw new UnsupportedOperationException("not exercised by these tests");
        }
    }

    private static final class NoopBackend implements BackendPort {
        @Override
        public String fetchPlan(String workflowId, String versionId) {
            return "{}";
        }

        @Override
        public ExecutionActivities.Session startSession(ExecutionActivities.SessionRequest r) {
            return new ExecutionActivities.Session("s-1", 60);
        }

        @Override
        public void createInteraction(ExecutionActivities.InteractionRequest request) {}
    }
}
