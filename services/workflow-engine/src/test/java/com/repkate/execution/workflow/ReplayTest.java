package com.repkate.execution.workflow;

import com.repkate.execution.activities.ExecutionActivities;
import io.temporal.client.WorkflowClient;
import io.temporal.client.WorkflowOptions;
import io.temporal.common.WorkflowExecutionHistory;
import io.temporal.testing.TestWorkflowEnvironment;
import io.temporal.testing.WorkflowReplayer;
import io.temporal.worker.Worker;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.junit.jupiter.api.Test;

/**
 * Replay safety.
 *
 * <p>Temporal re-runs workflow code from history whenever a run resumes — after a
 * worker restart, or when a gate is answered days later. If the interpreter has
 * changed in a way that makes replay take a different path than the original, the
 * run does not fail gracefully: it gets permanently stuck.
 *
 * <p>The history here is a COMMITTED FIXTURE, recorded once from a real run. That
 * detail is the whole test: recording and replaying with the same code can never
 * detect drift, because both sides change together. Replaying yesterday's history
 * against today's interpreter is what catches it.
 *
 * <p>When a change legitimately alters the path, that is what
 * {@code Workflow.getVersion()} is for — add it at the change so old runs keep the
 * old branch, then re-record with {@code RECORD_HISTORY=1 mvn test -Dtest=ReplayTest}.
 * Re-recording to make a red test green is how you ship the bug this guards against.
 */
class ReplayTest {

    private static final String FIXTURE = "/replay/branch-gate-session.json";
    private static final String QUEUE = "replay-test";

    /**
     * A run covering every path the interpreter takes: a connector step, an
     * in-workflow conditional, a session that detaches and resumes on a signal, a
     * human gate, and token resolution against a prior step's output.
     */
    @Test
    void a_recorded_run_still_replays_against_the_current_interpreter() throws Exception {
        if (System.getenv("RECORD_HISTORY") != null) {
            rerecord();
            return;
        }
        WorkflowExecutionHistory history = WorkflowExecutionHistory.fromJson(readFixture());

        // The assertion IS the absence of a non-determinism error.
        WorkflowReplayer.replayWorkflowExecution(history, RunWorkflowImpl.class);
    }

    private static String readFixture() throws IOException {
        try (InputStream stream = ReplayTest.class.getResourceAsStream(FIXTURE)) {
            if (stream == null) {
                throw new IllegalStateException(
                        "missing " + FIXTURE + " — record it with RECORD_HISTORY=1");
            }
            return new String(stream.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    // ── recording ────────────────────────────────────────────────────────────

    private static final String PLAN = """
        {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
         "ops":[
           {"id":"read","executor":"connector","capabilityRef":"connector.gmail.read","input":{}},
           {"id":"check","executor":"logic",
            "input":{"left":"{{$.steps.read.output.count}}","operator":"greater_than","right":0}},
           {"id":"call","executor":"session.voice","input":{},
            "conditional":{"ref":"steps.check.output.passed","equals":true}},
           {"id":"approve","executor":"human","input":{"prompt":"ship it?"}},
           {"id":"record","executor":"connector","capabilityRef":"connector.sheets.append",
            "input":{"outcome":"{{$.steps.call.output.outcome}}"}}
         ],
         "outputs":{"done":"{{$.steps.record.output.ok}}"}}
        """;

    private void rerecord() throws IOException {
        try (TestWorkflowEnvironment env = TestWorkflowEnvironment.newInstance()) {
            Worker worker = env.newWorker(QUEUE);
            worker.registerWorkflowImplementationTypes(RunWorkflowImpl.class);
            worker.registerActivitiesImplementations(new ReplayActivities());
            env.start();

            String workflowId = "run:wf:replay-1";
            RunWorkflow workflow = env.getWorkflowClient().newWorkflowStub(
                    RunWorkflow.class,
                    WorkflowOptions.newBuilder()
                            .setTaskQueue(QUEUE)
                            .setWorkflowId(workflowId)
                            .build());

            WorkflowClient.start(
                    workflow::run,
                    new RunWorkflow.RunCommand("wf", "v1", "run_1", Map.of(), "case", null, null));
            workflow.sessionCompleted(
                    new RunWorkflow.SessionReport("session-1", Map.of("outcome", "interested")));
            workflow.gateAnswered(new RunWorkflow.GateAnswer("approve", Map.of("decision", "yes")));
            io.temporal.client.WorkflowStub.fromTyped(workflow).getResult(Map.class);

            Files.writeString(
                    Path.of("src/test/resources" + FIXTURE),
                    env.getWorkflowClient().fetchHistory(workflowId).toJson(true));
        }
    }

    private record ReplayActivities() implements ExecutionActivities {

        @Override
        public void reportRun(String runId, RunReport report) {}

        @Override
        public String fetchPlan(String workflowId, String versionId) {
            return PLAN;
        }

        @Override
        public Map<String, Object> executeStep(StepRequest request) {
            return Map.of("count", 3, "ok", true);
        }

        @Override
        public Session startSession(SessionRequest request) {
            return new Session("session-1", 3600);
        }

        @Override
        public void createInteraction(InteractionRequest request) {}
    }
}
