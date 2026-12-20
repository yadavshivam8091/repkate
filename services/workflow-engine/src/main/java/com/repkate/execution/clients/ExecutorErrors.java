package com.repkate.execution.clients;

import io.temporal.failure.ApplicationFailure;
import java.time.Duration;

/**
 * The single translation from the executor contract's error shape to Temporal's
 * retry machinery. Clients throw through here and nowhere else, so whether a
 * failure retries is decided in one place rather than at each call site.
 */
public final class ExecutorErrors {

    private ExecutorErrors() {}

    public static ExecutorError of(String kind, String message, Long retryAfterSec) {
        return new ExecutorError(
                ExecutorError.Kind.from(kind), message == null ? "" : message, retryAfterSec);
    }

    /**
     * When the body tells us nothing usable, fall back to the status. 4xx is the
     * caller's fault and will not improve; anything else gets another attempt,
     * because a retry is cheap and a wrongly-dead run is not.
     */
    public static ExecutorError fromStatus(int statusCode) {
        return fromStatus(statusCode, null);
    }

    /** @param body the callee's response, truncated — a bare status says nothing about why */
    public static ExecutorError fromStatus(int statusCode, String body) {
        boolean permanent = statusCode >= 400 && statusCode < 500 && statusCode != 429;
        String detail = body == null || body.isBlank()
                ? ""
                : ": " + (body.length() > 500 ? body.substring(0, 500) + "…" : body);
        return new ExecutorError(
                permanent ? ExecutorError.Kind.PERMANENT : ExecutorError.Kind.TRANSIENT,
                "executor returned HTTP " + statusCode + detail,
                null);
    }

    public static ApplicationFailure toFailure(ExecutorError error) {
        return switch (error.kind()) {
            // Stops Temporal retrying immediately; the workflow's on_failure then
            // decides whether the run continues, skips, or asks a human.
            case PERMANENT ->
                    ApplicationFailure.newNonRetryableFailure(error.message(), error.kind().name());

            case TRANSIENT -> ApplicationFailure.newFailure(error.message(), error.kind().name());

            // A provider saying "wait 30s" is telling us its interval; honouring it
            // beats guessing, and stops a tenant's steps hammering a throttled API.
            case RATE_LIMITED -> error.retryAfterSec() == null
                    ? ApplicationFailure.newFailure(error.message(), error.kind().name())
                    : ApplicationFailure.newFailureWithCauseAndDelay(
                            error.message(),
                            error.kind().name(),
                            null,
                            Duration.ofSeconds(error.retryAfterSec()));
        };
    }
}
