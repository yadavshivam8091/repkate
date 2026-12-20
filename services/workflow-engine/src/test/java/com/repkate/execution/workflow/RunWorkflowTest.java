package com.repkate.execution.workflow;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import com.repkate.execution.activities.ExecutionActivities;
import io.temporal.client.WorkflowClient;
import io.temporal.client.WorkflowFailedException;
import io.temporal.client.WorkflowOptions;
import io.temporal.testing.TestWorkflowEnvironment;
import io.temporal.worker.Worker;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * The interpreter against a real Temporal test environment with stubbed activities.
 * These are the design's load-bearing claims: a branch runs one arm, a gate holds no
 * worker, a session detaches and resumes on a signal, and the whole thing replays.
 */
class RunWorkflowTest {

    private static final String QUEUE = "test-workflow";
    private static final String AGENT_QUEUE = "test-agent";

    private TestWorkflowEnvironment env;
    private Worker worker;
    private WorkflowClient client;
    private StubActivities stub;

    @BeforeEach
    void setUp() {
        env = TestWorkflowEnvironment.newInstance();
        worker = env.newWorker(QUEUE);
        worker.registerWorkflowImplementationFactory(
                RunWorkflow.class, () -> new RunWorkflowImpl(AGENT_QUEUE), RunWorkflowImpl.OPTIONS);
        stub = new StubActivities();
        worker.registerActivitiesImplementations(stub);
        // Stands in for the Python runner. The engine starts it by NAME on its own
        // queue, so a Java double on that queue is indistinguishable from the real one.
        env.newWorker(AGENT_QUEUE).registerWorkflowImplementationTypes(FakeAgentRun.class);
        client = env.getWorkflowClient();
    }

    @AfterEach
    void tearDown() {
        env.close();
    }

    // ── the interpreter ──────────────────────────────────────────────────────

    @Test
    void runs_ops_in_order_and_publishes_outputs() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"read","executor":"connector","capabilityRef":"connector.gmail.read","input":{}},
               {"id":"send","executor":"connector","capabilityRef":"connector.slack.send",
                "input":{"text":"got {{$.steps.read.output.count}}"}}
             ],
             "outputs":{"sent":"{{$.steps.send.output.ok}}"}}
            """;
        stub.outputs = Map.of(
                "read", Map.of("count", 3L),
                "send", Map.of("ok", true));

        Map<String, Object> result = start().run(command());

        assertThat(stub.executed).containsExactly("read", "send");
        // The token resolved against the previous op's real output.
        assertThat(stub.inputFor("send")).containsEntry("text", "got 3");
        assertThat(result).containsEntry("sent", true);
    }

    @Test
    void the_fired_triggers_event_resolves_as_its_step_output() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "triggers":[{"id":"new_email","capabilityRef":"connector.gmail.new_email"}],
             "ops":[
               {"id":"send","executor":"connector","capabilityRef":"connector.slack.send",
                "input":{"text":"got: {{$.steps.new_email.output.subject}}"}}
             ]}
            """;
        stub.outputs = Map.of("send", Map.of("ok", true));

        start().run(new RunWorkflow.RunCommand(
                "wf", "v1", "run_1", Map.of(), "case-1",
                "connector.gmail.new_email", Map.of("subject", "Invoice #42")));

        // No read step in the plan — the trigger's payload IS the step output.
        assertThat(stub.inputFor("send")).containsEntry("text", "got: Invoice #42");

        // And it is reported, so the payload survives this run: a projection that
        // keys rows on the trigger's fields has nowhere else to read them from.
        List<ExecutionActivities.StepReport> steps = stub.runReports.getFirst().steps();
        assertThat(steps).extracting(ExecutionActivities.StepReport::opId)
                .containsExactly("new_email", "send");
        assertThat(steps.getFirst().output()).containsEntry("subject", "Invoice #42");
    }

    @Test
    void a_step_output_is_unwrapped_from_the_executor_envelope() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"total","executor":"connector","capabilityRef":"transform.jsonata.apply","input":{}},
               {"id":"check","executor":"logic","capabilityRef":"logic.condition.evaluate",
                "input":{"left":"{{$.steps.total.output.result}}","operator":"greater_than","right":10}}
             ],
             "outputs":{"passed":"{{$.steps.check.output.passed}}"}}
            """;
        stub.outputs = Map.of("total", Map.of("result", 42L));

        // The condition reads the previous step's output, so a run that records the
        // {status, output} envelope instead of the output resolves it to null.
        assertThat(start().run(command())).containsEntry("passed", true);
    }

    @Test
    void a_finished_run_reports_every_step_once() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"total","executor":"connector","capabilityRef":"transform.jsonata.apply","input":{}},
               {"id":"check","executor":"logic","capabilityRef":"logic.condition.evaluate",
                "input":{"left":"{{$.steps.total.output.result}}","operator":"greater_than","right":10}}
             ]}
            """;
        stub.outputs = Map.of("total", Map.of("result", 42L));

        start().run(command());

        // One report for the whole run, carrying each op's unwrapped output —
        // reporting per step would re-send what history already holds.
        assertThat(stub.runReports).hasSize(1);
        List<ExecutionActivities.StepReport> steps = stub.runReports.getFirst().steps();
        assertThat(steps).extracting(ExecutionActivities.StepReport::opId)
                .containsExactly("total", "check");
        assertThat(steps).allSatisfy(step -> assertThat(step.status()).isEqualTo("completed"));
        assertThat(steps.getFirst().output()).containsEntry("result", 42);
    }

    @Test
    void a_failed_run_still_reports_the_steps_that_ran() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"ok","executor":"connector","capabilityRef":"connector.a.b","input":{}},
               {"id":"boom","executor":"connector","capabilityRef":"connector.c.d","input":{}}
             ]}
            """;
        stub.outputs = Map.of("ok", Map.of("done", true));
        stub.failOn = "boom";

        assertThatThrownBy(() -> start().run(command())).isInstanceOf(WorkflowFailedException.class);

        // The failing run is the one whose steps you actually need.
        assertThat(stub.runReports).hasSize(1);
        assertThat(stub.runReports.getFirst().steps())
                .extracting(ExecutionActivities.StepReport::opId, ExecutionActivities.StepReport::status)
                .containsExactly(tuple("ok", "completed"), tuple("boom", "failed"));
    }

    @Test
    void a_bad_condition_type_fails_the_run_rather_than_hanging() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[{"id":"check","executor":"logic","capabilityRef":"logic.condition.evaluate",
                     "input":{"left":"not a number","operator":"greater_than","right":10}}]}
            """;

        // Without OPTIONS this retries the workflow task forever and the caller
        // never learns the run is dead.
        assertThatThrownBy(() -> start().run(command()))
                .isInstanceOf(WorkflowFailedException.class);
    }

    @Test
    void conditional_false_skips_its_op() {
        stub.plan = branchingPlan();
        stub.outputs = Map.of("check", Map.of("passed", true));

        start().run(command());

        // "check" is a logic op — evaluated in the workflow, never dispatched.
        assertThat(stub.executed).containsExactly("on_true");
    }

    @Test
    void the_other_arm_runs_when_the_condition_fails() {
        stub.plan = branchingPlan();
        stub.conditionInput = Map.of("left", 1L, "operator", "greater_than", "right", 100L);

        start().run(command());

        assertThat(stub.executed).containsExactly("on_false");
    }

    // ── gates ────────────────────────────────────────────────────────────────

    @Test
    void a_gate_waits_for_a_signal_then_continues() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"approve","executor":"human","input":{"prompt":"ok?"}},
               {"id":"after","executor":"connector","capabilityRef":"connector.slack.send",
                "input":{"decision":"{{$.steps.approve.output.decision}}"}}
             ]}
            """;
        stub.outputs = Map.of("after", Map.of("ok", true));

        RunWorkflow workflow = start();
        WorkflowClient.start(workflow::run, command());

        // Nothing past the gate has run; the interaction was recorded for the UI.
        env.sleep(Duration.ofMinutes(1));
        assertThat(stub.executed).isEmpty();
        assertThat(stub.interactions).containsExactly("approve");
        assertThat(workflow.status()).isEqualTo("approve");

        workflow.gateAnswered(new RunWorkflow.GateAnswer("approve", Map.of("decision", "yes")));
        WorkflowStub.of(workflow).getResult(Map.class);

        assertThat(stub.executed).containsExactly("after");
        assertThat(stub.inputFor("after")).containsEntry("decision", "yes");
        // The command's run id, not the Temporal workflow id — the backend looks the
        // run up by this, and a workflow id would 404 and strand the gate.
        assertThat(stub.interactionRunIds).containsExactly("run_1");
    }

    @Test
    void a_gate_that_is_never_answered_fails_the_run() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[{"id":"approve","executor":"human","input":{}}]}
            """;

        RunWorkflow workflow = start();
        // The test clock skips the 7 days without waiting for them.
        assertThatThrownBy(() -> workflow.run(command()))
                .isInstanceOf(WorkflowFailedException.class);
    }

    // ── sessions ─────────────────────────────────────────────────────────────

    @Test
    void a_session_detaches_and_resumes_when_the_container_reports() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"call","executor":"session.voice","input":{"phone":"+91"}},
               {"id":"record","executor":"connector","capabilityRef":"connector.sheets.append",
                "input":{"outcome":"{{$.steps.call.output.outcome}}"}}
             ]}
            """;
        stub.outputs = Map.of("record", Map.of("ok", true));

        RunWorkflow workflow = start();
        WorkflowClient.start(workflow::run, command());

        // startSession returned immediately; the run is parked on the report.
        env.sleep(Duration.ofMinutes(5));
        assertThat(stub.sessionsStarted).containsExactly("voice");
        assertThat(stub.executed).isEmpty();

        workflow.sessionCompleted(
                new RunWorkflow.SessionReport("session-1", Map.of("outcome", "interested")));
        WorkflowStub.of(workflow).getResult(Map.class);

        assertThat(stub.executed).containsExactly("record");
        assertThat(stub.inputFor("record")).containsEntry("outcome", "interested");
    }

    @Test
    void a_session_that_never_reports_is_skipped_when_the_author_said_skip() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"call","executor":"session.voice","input":{},
                "onFailure":{"strategy":"skip"}},
               {"id":"record","executor":"connector","capabilityRef":"connector.sheets.append",
                "input":{}}
             ]}
            """;
        stub.sessionTtlSec = 60;
        stub.outputs = Map.of("record", Map.of("ok", true));

        start().run(command());

        // The run carried on past the dead container rather than failing.
        assertThat(stub.executed).containsExactly("record");
    }

    // ── agent_workflow ───────────────────────────────────────────────────────

    @Test
    void an_agent_plan_is_handed_to_the_agent_queue_and_its_output_is_the_runs_output() {
        stub.plan = """
            {"schemaVersion":"plan.v1","kind":"agent_workflow","workflowId":"wf","versionId":"v1",
             "agent":{"instructions":"reconcile","output_schema":{"type":"object"}},
             "ops":[]}
            """;

        Map<String, Object> result = start().run(command());

        assertThat(result).containsEntry("ran", true);
        // Its own runId travelled down. A pass-through parent mints no second run row.
        assertThat(result).containsEntry("run_id", "run_1");
        // The plan went over whole, so the agent half of plan.v1 is read on one side.
        assertThat(String.valueOf(result.get("plan"))).contains("\"instructions\":\"reconcile\"");
        // No ops were walked, so there is nothing to report and nothing was reported.
        assertThat(stub.executed).isEmpty();
        assertThat(stub.runReports).isEmpty();
    }

    @Test
    void a_plan_with_no_kind_is_an_ordinary_workflow() {
        stub.plan = """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[{"id":"read","executor":"connector","capabilityRef":"connector.gmail.read","input":{}}]}
            """;
        stub.outputs = Map.of("read", Map.of("count", 1L));

        start().run(command());

        assertThat(stub.executed).containsExactly("read");
    }

    /** The Python `AgentRunWorkflow`, minus the agent. */
    @io.temporal.workflow.WorkflowInterface
    public interface AgentRun {
        @io.temporal.workflow.WorkflowMethod(name = "AgentRunWorkflow")
        Map<String, Object> run(Map<String, Object> command);
    }

    public static class FakeAgentRun implements AgentRun {
        @Override
        public Map<String, Object> run(Map<String, Object> command) {
            return Map.of(
                    "ran", true,
                    "run_id", command.get("run_id"),
                    "plan", command.get("plan"));
        }
    }

    // ── helpers ──────────────────────────────────────────────────────────────

    private RunWorkflow start() {
        env.start();
        return client.newWorkflowStub(
                RunWorkflow.class,
                WorkflowOptions.newBuilder()
                        .setTaskQueue(QUEUE)
                        .setWorkflowId("run:wf:test-1")
                        .build());
    }

    private static RunWorkflow.RunCommand command() {
        return new RunWorkflow.RunCommand("wf", "v1", "run_1", Map.of(), "case-1", null, null);
    }

    private static String branchingPlan() {
        return """
            {"schemaVersion":"plan.v1","workflowId":"wf","versionId":"v1",
             "ops":[
               {"id":"check","executor":"logic","input":{"left":84,"operator":"greater_than","right":70}},
               {"id":"on_true","executor":"connector","capabilityRef":"connector.slack.send","input":{},
                "conditional":{"ref":"steps.check.output.passed","equals":true}},
               {"id":"on_false","executor":"connector","capabilityRef":"connector.sheets.append","input":{},
                "conditional":{"ref":"steps.check.output.passed","equals":false}}
             ]}
            """;
    }

    /** Records what the interpreter asked for and hands back canned outputs. */
    static class StubActivities implements ExecutionActivities {
        String plan;
        Map<String, Object> outputs = Map.of();
        Map<String, Object> conditionInput;
        long sessionTtlSec = 3600;

        final List<String> executed = new ArrayList<>();
        final List<String> sessionsStarted = new ArrayList<>();
        final List<String> interactions = new ArrayList<>();
        final List<String> interactionRunIds = new ArrayList<>();
        final List<ExecutionActivities.RunReport> runReports = new ArrayList<>();
        String failOn;
        final Map<String, Map<String, Object>> inputs = new java.util.LinkedHashMap<>();

        Map<String, Object> inputFor(String opId) {
            return inputs.get(opId);
        }

        @Override
        public String fetchPlan(String workflowId, String versionId) {
            // The condition override lets one plan drive both branch tests.
            return conditionInput == null
                    ? plan
                    : plan.replace(
                            "{\"left\":84,\"operator\":\"greater_than\",\"right\":70}",
                            "{\"left\":1,\"operator\":\"greater_than\",\"right\":100}");
        }

        @Override
        public Map<String, Object> executeStep(StepRequest request) {
            executed.add(request.opId());
            inputs.put(request.opId(), request.input());
            if (request.opId().equals(failOn)) {
                throw io.temporal.failure.ApplicationFailure.newNonRetryableFailure(
                        "boom", "PERMANENT");
            }
            // The real executors' envelope, not the bare output — a stub that
            // returned the output directly would hide the unwrap entirely.
            return Map.of("status", "ok", "output", outputs.getOrDefault(request.opId(), Map.of()));
        }

        @Override
        public Session startSession(SessionRequest request) {
            sessionsStarted.add(request.kind());
            return new Session("session-1", sessionTtlSec);
        }

        @Override
        public void reportRun(String runId, ExecutionActivities.RunReport report) {
            runReports.add(report);
        }

        @Override
        public void createInteraction(InteractionRequest request) {
            interactions.add(request.opId());
            interactionRunIds.add(request.runId());
        }
    }

    /** Temporal's untyped stub, for awaiting a workflow started asynchronously. */
    private static final class WorkflowStub {
        static io.temporal.client.WorkflowStub of(RunWorkflow workflow) {
            return io.temporal.client.WorkflowStub.fromTyped(workflow);
        }
    }
}
