package com.repkate.execution.plan.model;

import java.util.Map;

/**
 * One executable step, already compiled. The interpreter runs ops in list order,
 * skips those whose {@code conditional} is false, and routes the rest by
 * {@code executor}.
 *
 * @param id           unique within the plan; also the key its output is stored under
 * @param capabilityRef catalog address, e.g. {@code connector.gmail.send} — carried for
 *                      logging and for the executor to dispatch on
 * @param capabilityVersion immutable public contract version selected at publish
 * @param executor     the single routing truth, stamped at publish:
 *                     {@code logic} · {@code connector} · {@code agent} · {@code human} ·
 *                     {@code session.browser} · {@code session.voice} · {@code session.meet}
 * @param input        parameters, still holding {@code {{$.path}}} tokens — resolved per run
 * @param conditional  null means unconditional
 * @param connectionId which connection to use; the executor redeems it, never a raw secret
 */
public record Op(
        String id,
        String capabilityRef,
        String capabilityVersion,
        String executor,
        Map<String, Object> input,
        ConditionalNode conditional,
        String connectionId,
        OnFailure onFailure) {

    public static final String EXECUTOR_LOGIC = "logic";
    public static final String EXECUTOR_CONNECTOR = "connector";
    public static final String EXECUTOR_AGENT = "agent";
    public static final String EXECUTOR_HUMAN = "human";
    public static final String EXECUTOR_TIMER = "timer";
    public static final String SESSION_PREFIX = "session.";

    /** Sessions detach: start, release the slot, wait for a signal. */
    public boolean isSession() {
        return executor != null && executor.startsWith(SESSION_PREFIX);
    }

    /** The kind after {@code session.}, e.g. {@code browser}. */
    public String sessionKind() {
        return isSession() ? executor.substring(SESSION_PREFIX.length()) : null;
    }
}
