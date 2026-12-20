package com.repkate.execution.clients;

/**
 * The error half of the executor contract, as returned by the connector and agent
 * services. See {@link ExecutorErrors} for how it becomes a Temporal failure.
 *
 * <p>The {@code kind} is the whole point: executors classify their own failures, so
 * the engine never has to know that a Slack 429 means "wait" while a 403 means
 * "stop". Doc 16 §5.
 */
public record ExecutorError(Kind kind, String message, Long retryAfterSec) {

    public enum Kind {
        /** Network blip, 5xx, timeout — worth another attempt. */
        TRANSIENT,
        /** Bad input, revoked auth, unknown capability — another attempt cannot help. */
        PERMANENT,
        /** The provider said slow down; {@code retryAfterSec} may say for how long. */
        RATE_LIMITED;

        static Kind from(String value) {
            if (value == null) {
                return TRANSIENT;
            }
            return switch (value.toLowerCase()) {
                case "permanent" -> PERMANENT;
                case "rate_limited" -> RATE_LIMITED;
                // An unrecognised kind retries rather than kills the run: a newer
                // executor inventing a kind should not be fatal to an older engine.
                default -> TRANSIENT;
            };
        }
    }
}
