package com.repkate.execution.clients;

import static org.assertj.core.api.Assertions.assertThat;

import io.temporal.failure.ApplicationFailure;
import java.time.Duration;
import org.junit.jupiter.api.Test;

/**
 * Whether a failed step is retried is decided entirely here, so these assert the
 * three outcomes that matter: stop, retry, and wait-then-retry.
 */
class ExecutorErrorsTest {

    @Test
    void permanent_is_not_retried() {
        ApplicationFailure failure = ExecutorErrors.toFailure(
                ExecutorErrors.of("permanent", "unknown capability", null));

        assertThat(failure.isNonRetryable()).isTrue();
        assertThat(failure.getType()).isEqualTo("PERMANENT");
    }

    @Test
    void transient_is_retried() {
        ApplicationFailure failure = ExecutorErrors.toFailure(
                ExecutorErrors.of("transient", "connection reset", null));

        assertThat(failure.isNonRetryable()).isFalse();
    }

    @Test
    void rate_limited_waits_the_interval_the_provider_asked_for() {
        ApplicationFailure failure = ExecutorErrors.toFailure(
                ExecutorErrors.of("rate_limited", "slow down", 30L));

        assertThat(failure.isNonRetryable()).isFalse();
        assertThat(failure.getNextRetryDelay()).isEqualTo(Duration.ofSeconds(30));
    }

    @Test
    void rate_limited_without_an_interval_falls_back_to_normal_backoff() {
        ApplicationFailure failure = ExecutorErrors.toFailure(
                ExecutorErrors.of("rate_limited", "slow down", null));

        assertThat(failure.isNonRetryable()).isFalse();
        assertThat(failure.getNextRetryDelay()).isNull();
    }

    @Test
    void an_unrecognised_kind_retries_rather_than_killing_the_run() {
        // A newer executor inventing a kind must not be fatal to an older engine.
        assertThat(ExecutorErrors.of("teapot", "?", null).kind())
                .isEqualTo(ExecutorError.Kind.TRANSIENT);
    }

    @Test
    void client_errors_are_permanent_and_server_errors_are_not() {
        assertThat(ExecutorErrors.fromStatus(400).kind()).isEqualTo(ExecutorError.Kind.PERMANENT);
        assertThat(ExecutorErrors.fromStatus(403).kind()).isEqualTo(ExecutorError.Kind.PERMANENT);
        assertThat(ExecutorErrors.fromStatus(500).kind()).isEqualTo(ExecutorError.Kind.TRANSIENT);
        assertThat(ExecutorErrors.fromStatus(503).kind()).isEqualTo(ExecutorError.Kind.TRANSIENT);
    }

    @Test
    void a_429_is_transient_even_without_a_body_to_classify_it() {
        // 429 is the one 4xx that is always worth retrying.
        assertThat(ExecutorErrors.fromStatus(429).kind()).isEqualTo(ExecutorError.Kind.TRANSIENT);
    }
}
