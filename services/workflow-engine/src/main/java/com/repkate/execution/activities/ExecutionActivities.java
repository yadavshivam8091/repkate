package com.repkate.execution.activities;

import io.temporal.activity.ActivityInterface;
import java.util.Map;

/**
 * Everything the interpreter needs from the outside world. One interface because
 * these are four calls, not four subsystems — the implementations live with the
 * HTTP clients.
 *
 * <p>Errors are exceptions, not return values: an implementation maps the executor
 * contract's {@code kind} onto Temporal failures ({@code permanent} → non-retryable,
 * {@code transient} → retryable), so the workflow only ever sees a result or a throw.
 */
@ActivityInterface
public interface ExecutionActivities {

    /**
     * The compiled plan as raw JSON, version-pinned. Raw rather than parsed so the
     * sealed conditional tree never round-trips through a serializer — the workflow
     * parses it with the one reader that understands it.
     */
    String fetchPlan(String workflowId, String versionId);

    /**
     * Run one connector or agent step.
     *
     * <p>A map rather than a type parameter: which capability runs is decided at
     * runtime from plan data, so there is no {@code T} at the call site. A map is
     * also the honest shape — every capability declares an output <em>schema</em>,
     * and schemas are objects, so an output is never a bare list or scalar.
     */
    Map<String, Object> executeStep(StepRequest request);

    /** Start a session container. Returns as soon as it is accepted, not when it finishes. */
    Session startSession(SessionRequest request);

    /** Record the question a human needs to answer, so a gate shows up in the UI. */
    void createInteraction(InteractionRequest request);

    /**
     * Report every step's outcome, once, when the run ends.
     *
     * <p>Batched rather than reported per step because Temporal history already
     * holds each output — re-sending them one at a time would pay for the same
     * data twice. The backend queues this, so a database outage delays the record
     * rather than the run.
     */
    void reportRun(String runId, RunReport report);

    /**
     * @param input already resolved — no {@code {{...}}} tokens cross this boundary
     * @param connectionId the executor redeems this; raw secrets never travel, since
     *                     activity arguments are recorded in workflow history
     */
    record StepRequest(
            String runId,
            String opId,
            String capabilityRef,
            String capabilityVersion,
            String executor,
            Map<String, Object> input,
            String connectionId) {}

    /** @param ttlSec how long the container may live before the sweeper reaps it */
    record Session(String id, long ttlSec) {}

    record SessionRequest(
            String runId,
            String opId,
            String kind,
            Map<String, Object> input,
            String connectionId) {}

    record InteractionRequest(String runId, String opId, Map<String, Object> prompt) {}

    /** Every step of one finished run. Sent whether the run succeeded or failed. */
    record RunReport(java.util.List<StepReport> steps) {}

    /**
     * @param status completed | failed | skipped
     * @param output the step's own output, unwrapped — the same value later steps
     *               resolved their tokens against
     */
    record StepReport(
            String opId,
            String status,
            String startedAt,
            String completedAt,
            Long durationMs,
            Map<String, Object> output,
            String error) {}
}
