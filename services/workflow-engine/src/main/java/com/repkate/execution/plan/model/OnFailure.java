package com.repkate.execution.plan.model;

/**
 * What to do when an op fails, inherited from the authored workflow step.
 *
 * <p>Separate from Temporal's retry policy, which handles {@code transient} errors
 * automatically. This is the decision made once retries are exhausted or the error
 * is {@code permanent}.
 *
 * <p>{@code notifyUser} carries the JSON key {@code notify} — the plain name is taken
 * by {@link Object#notify()} and is illegal as a record component.
 */
public record OnFailure(Strategy strategy, boolean notifyUser) {

    public enum Strategy {
        /** Stop the run. The default. */
        FAIL,
        /** Skip this op and carry on. */
        SKIP,
        /** Park the run and ask a human. */
        HUMAN_TAKEOVER
    }

    public static final OnFailure DEFAULT = new OnFailure(Strategy.FAIL, false);
}
