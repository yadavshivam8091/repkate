package com.repkate.execution.config;

import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Everything this service needs to know about itself and its neighbours. One record
 * for the whole {@code repkate} prefix, bound from {@code application.yml}, so a URL
 * or timeout is never read from an env var mid-code.
 */
@ConfigurationProperties(prefix = "repkate")
public record ExecutionProperties(
        Role role,
        Service connectorService,
        Service agentService,
        Service backend,
        /** Sent as a bearer token on every internal call. */
        String serviceToken,
        StepReportQueue stepReportQueue) {

    public ExecutionProperties {
        role = role == null ? Role.BOTH : role;
        stepReportQueue = stepReportQueue == null ? StepReportQueue.disabled() : stepReportQueue;
    }

    /**
     * Where finished runs' steps are published.
     *
     * @param keyPrefix and {@code stream} together form the key the backend's
     *                  consumer reads; they must match its queue adapter exactly
     */
    public record StepReportQueue(String url, String keyPrefix, String stream) {

        public StepReportQueue {
            keyPrefix = keyPrefix == null || keyPrefix.isBlank() ? "repkate:local" : keyPrefix;
            stream = stream == null || stream.isBlank() ? "runs:steps" : stream;
        }

        static StepReportQueue disabled() {
            return new StepReportQueue(null, null, null);
        }

        /** No URL means no queue: the engine runs, it just reports nothing. */
        public boolean enabled() {
            return url != null && !url.isBlank();
        }
    }

    /**
     * Which half of this jar is running. One env var is the entire difference
     * between the two deployables, so scaling them apart is a compose change.
     */
    public enum Role {
        ENGINE,
        POLLER,
        /** Local development: one process doing everything. */
        BOTH;

        public boolean runsEngine() {
            return this == ENGINE || this == BOTH;
        }

        public boolean runsPoller() {
            return this == POLLER || this == BOTH;
        }
    }

    /**
     * @param requestTimeout must stay BELOW the activity's start-to-close timeout, or
     *                       Temporal retries while the callee is still working the
     *                       first request
     */
    /**
     * @param token bearer presented to THIS service. Each callee owns its own
     *              inbound secret — the backend and the connector service do not
     *              share one — so a single global token cannot authenticate both.
     *              Null falls back to {@code repkate.service-token}.
     */
    public record Service(
            String baseUrl, Duration connectTimeout, Duration requestTimeout, String token) {

        public Service {
            connectTimeout = connectTimeout == null ? Duration.ofSeconds(5) : connectTimeout;
            requestTimeout = requestTimeout == null ? Duration.ofMinutes(2) : requestTimeout;
        }
    }
}
