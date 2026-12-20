package com.repkate.execution.workflow;

import com.repkate.execution.activities.ExecutionActivities;
import com.repkate.execution.plan.ConditionOps;
import com.repkate.execution.plan.ConditionalEvaluator;
import com.repkate.execution.plan.PlanParser;
import com.repkate.execution.plan.RunState;
import com.repkate.execution.plan.TokenResolver;
import com.repkate.execution.plan.model.Op;
import com.repkate.execution.plan.model.Plan;
import io.temporal.activity.ActivityOptions;
import io.temporal.failure.ApplicationFailure;
import io.temporal.worker.WorkflowImplementationOptions;
import io.temporal.workflow.ChildWorkflowOptions;
import io.temporal.workflow.ChildWorkflowStub;
import io.temporal.workflow.Workflow;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The interpreter. Walks a compiled plan's ops in order, skips the ones whose
 * conditional is false, and routes the rest by executor.
 *
 * <p>There are no branches to follow at runtime: {@code then}/{@code else} were
 * lowered into conditionals at publish. A false conditional simply skips its op.
 *
 * <p>Everything here must be deterministic — no clock, no randomness, no I/O — so
 * that a replay after a worker restart takes exactly the same path. Side effects
 * live in activities; waiting costs nothing and holds no worker.
 */
public class RunWorkflowImpl implements RunWorkflow {

    /** A human may take days. Long enough to be generous, short enough to not leak forever. */
    private static final Duration GATE_TIMEOUT = Duration.ofDays(7);

    /** The workflow type the Python runner registers. This string is the contract. */
    private static final String AGENT_WORKFLOW_TYPE = "AgentRunWorkflow";

    /** Matches {@code config.TASK_QUEUE} in repkate-ai-agents. */
    static final String DEFAULT_AGENT_TASK_QUEUE = "agent";

    /**
     * A malformed plan or a bad condition type is the author's bug, not a transient
     * one. Without this Temporal retries the workflow task forever and the run hangs
     * silently instead of failing.
     */
    public static final WorkflowImplementationOptions OPTIONS =
            WorkflowImplementationOptions.newBuilder()
                    .setFailWorkflowExceptionTypes(
                            PlanParser.PlanFormatException.class,
                            ConditionOps.ConditionTypeException.class)
                    .build();

    private final ExecutionActivities activities = Workflow.newActivityStub(
            ExecutionActivities.class,
            ActivityOptions.newBuilder()
                    .setStartToCloseTimeout(Duration.ofMinutes(5))
                    .build());

    /**
     * Which queue the Python agent worker polls. Injected by {@link
     * com.repkate.execution.config.WorkerConfig} through a workflow factory; the
     * no-arg constructor exists for the replayer, which builds the class reflectively.
     */
    private final String agentTaskQueue;

    public RunWorkflowImpl() {
        this(DEFAULT_AGENT_TASK_QUEUE);
    }

    public RunWorkflowImpl(String agentTaskQueue) {
        this.agentTaskQueue = agentTaskQueue;
    }

    private final Map<String, Map<String, Object>> sessionReports = new HashMap<>();
    private final Map<String, Map<String, Object>> gateAnswers = new HashMap<>();
    private final List<ExecutionActivities.StepReport> stepReports = new ArrayList<>();
    private String status = "starting";
    /** The backend's run id, from the command — not the Temporal workflow id. */
    private String runId = "";

    @Override
    public Map<String, Object> run(RunCommand command) {
        // Null for a workflow started before runId existed on the command. Such a
        // run replays and finishes normally, it just has no id to report against.
        runId = command.runId() == null ? "" : command.runId();
        String planJson = activities.fetchPlan(command.workflowId(), command.versionId());
        Plan plan = PlanParser.parse(planJson);
        if (plan.isAgentWorkflow()) {
            return runAgent(planJson, command);
        }
        RunState state = new RunState(command.inputs());
        // The fired trigger's event is a step output like any other, so authored
        // refs (steps.<trigger_id>.output.subject) resolve with no special root.
        Plan.TriggerBinding fired = plan.firedTrigger(command.triggerRef());
        if (fired != null && command.triggerEvent() != null) {
            state.record(fired.id(), command.triggerEvent());
            // Reported too: nothing outside this run's memory persists the event.
            String at = Instant.ofEpochMilli(Workflow.currentTimeMillis()).toString();
            stepReports.add(new ExecutionActivities.StepReport(
                    fired.id(), "completed", at, at, 0L, command.triggerEvent(), null));
        }

        try {
            for (Op op : plan.ops()) {
                if (!ConditionalEvaluator.isSatisfied(op.conditional(), state)) {
                    continue;
                }
                status = op.id();
                runStep(op, plan, state);
            }
            status = "completed";
            return publishedOutputs(plan, state);
        } finally {
            // A failed run's steps are the ones worth having, so this reports on
            // both paths. Temporal history already holds the data; this is what
            // puts it somewhere queryable and longer-lived than the 24h retention.
            reportSteps();
        }
    }

    /**
     * Hand the whole run to the Python agent runner and wait for its answer.
     *
     * <p>Starting a child is a workflow COMMAND, not an activity: it consumes no
     * activity slot and holds no worker here. This parent is a durable await, which
     * costs nothing while the agent thinks.
     *
     * <p>The child gets this run's OWN {@code runId} — a pass-through parent does not
     * mint a second run row, and there are no steps on this side to report. An agent
     * nested inside a larger workflow is the case that would need its own row, and it
     * is deliberately not built.
     *
     * <p>The plan travels as raw JSON rather than a parsed agent block, so the agent
     * half of plan.v1 is read on the Python side only and its shape can move without
     * touching Java.
     */
    private Map<String, Object> runAgent(String planJson, RunCommand command) {
        status = AGENT_WORKFLOW_TYPE;
        ChildWorkflowStub agent = Workflow.newUntypedChildWorkflowStub(
                AGENT_WORKFLOW_TYPE,
                ChildWorkflowOptions.newBuilder()
                        .setTaskQueue(agentTaskQueue)
                        // Derived from the parent's id, so a duplicate delivery that
                        // Temporal already rejected upstream cannot produce a second
                        // agent run here either.
                        .setWorkflowId(Workflow.getInfo().getWorkflowId() + ":agent")
                        .build());

        // Snake case on purpose: the callee is Python, and these keys are its
        // parameter names. See `contract.AgentRunCommand` in repkate-ai-agents.
        Map<String, Object> start = new LinkedHashMap<>();
        start.put("run_id", runId);
        start.put("workflow_id", command.workflowId());
        start.put("version_id", command.versionId());
        start.put("inputs", command.inputs() == null ? Map.of() : command.inputs());
        start.put("plan", planJson);

        @SuppressWarnings("unchecked")
        Map<String, Object> output = agent.execute(Map.class, start);
        status = "completed";
        return output == null ? Map.of() : output;
    }

    /** Execute one op, recording its outcome for the end-of-run report. */
    private void runStep(Op op, Plan plan, RunState state) {
        long startedAt = Workflow.currentTimeMillis();
        try {
            Object output = execute(op, plan, state);
            state.record(op.id(), output);
            stepReports.add(report(op, "completed", startedAt, output, null));
        } catch (RuntimeException failure) {
            stepReports.add(report(op, "failed", startedAt, null, failure.getMessage()));
            throw failure;
        }
    }

    private ExecutionActivities.StepReport report(
            Op op, String status, long startedAt, Object output, String error) {
        long completedAt = Workflow.currentTimeMillis();
        return new ExecutionActivities.StepReport(
                op.id(),
                status,
                Instant.ofEpochMilli(startedAt).toString(),
                Instant.ofEpochMilli(completedAt).toString(),
                completedAt - startedAt,
                // Schemas are objects, but a skipped op records nothing and a
                // handful of executors return a bare value; both must survive.
                output instanceof Map<?, ?> map ? asStringKeyed(map) : Map.of(),
                error);
    }

    private void reportSteps() {
        if (runId.isEmpty() || stepReports.isEmpty()) {
            return;
        }
        activities.reportRun(runId, new ExecutionActivities.RunReport(List.copyOf(stepReports)));
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asStringKeyed(Map<?, ?> map) {
        return (Map<String, Object>) map;
    }

    private Object execute(Op op, Plan plan, RunState state) {
        Map<String, Object> input = TokenResolver.resolve(op.input(), state);

        return switch (op.executor()) {
            // Evaluated right here: it reads run state and touches nothing else, so
            // dispatching it would be a network round trip to compare two numbers.
            case Op.EXECUTOR_LOGIC -> ConditionOps.evaluate(input, plan.strictTypes());
            case Op.EXECUTOR_HUMAN -> awaitGate(op, input);
            // A durable timer. Workflow.sleep occupies no worker and survives a
            // restart, so "wait two days then follow up" costs nothing to hold.
            case Op.EXECUTOR_TIMER -> sleep(input);
            default -> op.isSession() ? awaitSession(op, input) : executeStep(op, input);
        };
    }

    private Object executeStep(Op op, Map<String, Object> input) {
        Map<String, Object> response = activities.executeStep(new ExecutionActivities.StepRequest(
                runId(), op.id(), op.capabilityRef(), op.capabilityVersion(),
                op.executor(), input, op.connectionId()));
        // Executors reply with an {status, output} envelope; run state holds the
        // output alone, which is what `steps.<id>.output.<path>` reads.
        return response == null ? null : response.getOrDefault("output", response);
    }

    /**
     * Start the container, then wait for it to report. The activity returns as soon
     * as the session is accepted, so an 18-minute call occupies a worker for about a
     * second — the rest is a wait that costs nothing and survives a worker restart.
     */
    private Map<String, Object> awaitSession(Op op, Map<String, Object> input) {
        ExecutionActivities.Session session = activities.startSession(
                new ExecutionActivities.SessionRequest(
                        runId(), op.id(), op.sessionKind(), input, op.connectionId()));

        boolean reported = Workflow.await(
                Duration.ofSeconds(session.ttlSec()),
                () -> sessionReports.containsKey(session.id()));

        if (reported) {
            return sessionReports.remove(session.id());
        }
        // Business outcomes ("nobody answered") arrive as a normal report. Silence
        // past the TTL means the container died or never called back.
        return onFailure(op, "session " + session.id() + " did not report within "
                + session.ttlSec() + "s", "SESSION_NO_REPORT", input);
    }

    /** {@code seconds} or an ISO-8601 {@code until}; whichever is present. */
    private Map<String, Object> sleep(Map<String, Object> input) {
        Duration duration = durationOf(input);
        if (!duration.isZero() && !duration.isNegative()) {
            Workflow.sleep(duration);
        }
        return Map.of("waited", true);
    }

    private Duration durationOf(Map<String, Object> input) {
        Object seconds = input.get("seconds");
        if (seconds instanceof Number number) {
            return Duration.ofSeconds(number.longValue());
        }
        Object until = input.get("until");
        if (until != null) {
            // A past instant means "do not wait" rather than an error: the
            // deadline simply already passed while the run was queued.
            Duration remaining = Duration.between(
                    Workflow.currentTimeMillis() > 0
                            ? java.time.Instant.ofEpochMilli(Workflow.currentTimeMillis())
                            : java.time.Instant.EPOCH,
                    java.time.Instant.parse(String.valueOf(until)));
            return remaining.isNegative() ? Duration.ZERO : remaining;
        }
        return Duration.ZERO;
    }

    private Map<String, Object> awaitGate(Op op, Map<String, Object> input) {
        activities.createInteraction(
                new ExecutionActivities.InteractionRequest(runId(), op.id(), input));

        boolean answered = Workflow.await(GATE_TIMEOUT, () -> gateAnswers.containsKey(op.id()));
        if (answered) {
            return gateAnswers.remove(op.id());
        }
        return onFailure(op, "gate " + op.id() + " went unanswered", "GATE_TIMEOUT", input);
    }

    /** The author's policy decides; nothing here overrides it. */
    private Map<String, Object> onFailure(
            Op op, String message, String type, Map<String, Object> input) {
        return switch (op.onFailure().strategy()) {
            // No output recorded, so conditionals downstream of this op are false.
            case SKIP -> null;
            case HUMAN_TAKEOVER -> awaitGate(op, input);
            // Non-retryable on purpose: retrying would place a second call while the
            // first may still be live. Never auto-repeat a real-world side effect.
            case FAIL -> throw ApplicationFailure.newNonRetryableFailure(message, type);
        };
    }

    private static Map<String, Object> publishedOutputs(Plan plan, RunState state) {
        Map<String, Object> outputs = new LinkedHashMap<>();
        plan.outputs().forEach((name, token) ->
                outputs.put(name, TokenResolver.resolve(Map.of("v", token), state).get("v")));
        return outputs;
    }

    private String runId() {
        return runId;
    }

    @Override
    public void sessionCompleted(SessionReport report) {
        // Signals can land before the await starts; Temporal buffers them, so
        // recording here and letting the condition re-check is race-free.
        sessionReports.put(report.sessionId(), report.output());
    }

    @Override
    public void gateAnswered(GateAnswer answer) {
        gateAnswers.put(answer.opId(), answer.answer());
    }

    @Override
    public String status() {
        return status;
    }
}
