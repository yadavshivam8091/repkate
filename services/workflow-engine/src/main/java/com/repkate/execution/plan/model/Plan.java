package com.repkate.execution.plan.model;

import java.util.List;
import java.util.Map;

/**
 * A compiled workflow, version-pinned. Produced once by the backend at publish and
 * fetched per run — the engine never reads {@code workflow.v1}, so composer churn
 * stops at this contract.
 *
 * @param kind        {@code workflow} walks {@code ops}; {@code agent_workflow} is a
 *                    single agent whose loop runs in Python. The engine is still the
 *                    front door for both — see {@code RunWorkflowImpl}.
 * @param triggers    the workflow's trigger bindings (empty = manual-only); the FIRED
 *                    trigger's event is seeded under {@code steps.<id>.output}
 * @param ops         execution order; the interpreter walks this list start to finish
 * @param outputs     run outputs to publish, each a {@code {{$.path}}} token
 * @param strictTypes when true (the default) a condition on mismatched types is an
 *                    error rather than a coercion — {@code "10" > "9"} is false as
 *                    text and true as numbers, and guessing is how a workflow does
 *                    the wrong thing forever
 */
public record Plan(
        String schemaVersion,
        String workflowId,
        String versionId,
        String kind,
        List<TriggerBinding> triggers,
        List<Op> ops,
        Map<String, String> outputs,
        boolean strictTypes) {

    public static final String SCHEMA_VERSION = "plan.v1";

    /** The default. Everything that is not an agent walks {@code ops} as it always has. */
    public static final String KIND_WORKFLOW = "workflow";

    /**
     * One agent, looping. The loop is a Temporal workflow written in Python, on its
     * own task queue, because the model call and the tool dispatch belong next to the
     * SDK that makes them — not reimplemented here in Java.
     */
    public static final String KIND_AGENT_WORKFLOW = "agent_workflow";

    public boolean isAgentWorkflow() {
        return KIND_AGENT_WORKFLOW.equals(kind);
    }

    /** One trigger: the op id its event is readable under, and its capability ref. */
    public record TriggerBinding(String id, String capabilityRef) {}

    /** The trigger a run started from: by ref when given, else the sole binding. */
    public TriggerBinding firedTrigger(String triggerRef) {
        if (triggerRef != null && !triggerRef.isEmpty()) {
            for (TriggerBinding binding : triggers) {
                if (triggerRef.equals(binding.capabilityRef())) {
                    return binding;
                }
            }
        }
        return triggers.size() == 1 ? triggers.getFirst() : null;
    }
}
