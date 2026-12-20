package com.repkate.execution.workflow;

import io.temporal.workflow.QueryMethod;
import io.temporal.workflow.SignalMethod;
import io.temporal.workflow.WorkflowInterface;
import io.temporal.workflow.WorkflowMethod;
import java.util.Map;

/**
 * One run of one workflow. There is a single implementation of this interface for
 * every workflow a customer ever builds — the differences are all data in the plan.
 *
 * <p>Workflow id is {@code run:{workflowId}:{dedupeKey}}, so duplicate delivery from
 * a poll, a webhook retry, or a repeated schedule fire is rejected by Temporal rather
 * than guarded against in code.
 */
@WorkflowInterface
public interface RunWorkflow {

    @WorkflowMethod
    Map<String, Object> run(RunCommand command);

    /** A session container finished. Sent by the backend after it verifies the callback. */
    @SignalMethod
    void sessionCompleted(SessionReport report);

    /** A human answered a gate. */
    @SignalMethod
    void gateAnswered(GateAnswer answer);

    /** Which op is executing, for the run list. Progress detail rides run events, not this. */
    @QueryMethod
    String status();

    /**
     * @param runId the backend's run id. Sent explicitly rather than parsed out of
     *              the Temporal workflow id, which is the backend's naming scheme
     *              and not something this service should know how to take apart.
     * @param triggerRef capability ref of the trigger that fired, null for manual runs
     * @param triggerEvent the fired event's payload, readable as the trigger's output
     */
    record RunCommand(
            String workflowId,
            String versionId,
            String runId,
            Map<String, Object> inputs,
            String caseKey,
            String triggerRef,
            Map<String, Object> triggerEvent) {}

    record SessionReport(String sessionId, Map<String, Object> output) {}

    record GateAnswer(String opId, Map<String, Object> answer) {}
}
