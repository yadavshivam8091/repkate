package com.repkate.execution.clients;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.repkate.execution.activities.ExecutionActivities.StepRequest;
import java.util.List;
import java.util.Map;

/**
 * Running one step somewhere else. Transport-agnostic on purpose: the HTTP binding
 * lives in {@link ExecutorHttpClient}, and swapping to gRPC or an in-process call
 * means another implementation of this interface, nothing else.
 *
 * <p>One port serves both the connector service and the agent service — they speak
 * the identical {@code /v1/execute} contract and differ only by base URL.
 */
public interface ExecutorPort {

    Map<String, Object> execute(ExecuteRequest request);

    /** The exact connector-service wire contract; Temporal-only fields never leave the engine. */
    record ExecuteRequest(
            @JsonProperty("capability") String capability,
            @JsonProperty("capability_version") String capabilityVersion,
            @JsonProperty("connection_id") String connectionId,
            @JsonProperty("input") Map<String, Object> input) {

        public static ExecuteRequest from(StepRequest request) {
            return new ExecuteRequest(
                    request.capabilityRef(),
                    request.capabilityVersion(),
                    request.connectionId(),
                    request.input());
        }
    }

    /**
     * Fetch one page of new records for a poll source. Same service, same
     * credentials, same rate budget as run steps — which is what stops polling from
     * quietly eating the provider quota a live run needs.
     */
    PollPage poll(PollRequest request);

    record PollRequest(String capabilityRef, String connectionId, String cursor, int limit) {}

    /**
     * @param nextCursor null means the provider gave us no new position; the caller
     *                   keeps the one it had rather than restarting from the beginning
     */
    record PollPage(List<Map<String, Object>> records, String nextCursor) {}
}
