package com.repkate.execution.poller;

import io.temporal.api.workflowservice.v1.CountWorkflowExecutionsRequest;
import io.temporal.client.WorkflowClient;
import java.util.HashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * How many runs an account already has in flight, so one tenant's first sync
 * cannot starve every other customer.
 *
 * <p>Without this, a HubSpot connection returning 10,000 contacts fills the queue
 * and everyone else waits behind it — head-of-line blocking, the most common way a
 * one-run-per-record design fails in production.
 *
 * <p>Counted by asking Temporal rather than by keeping our own counter. A counter
 * would need incrementing here and decrementing when a run ends, which the poller
 * never sees — so it would drift, and a drifted counter that reads high blocks a
 * tenant forever. Temporal already knows exactly what is running.
 *
 * <p>Requires the {@code AccountId} custom search attribute on the namespace:
 * {@code temporal operator search-attribute create --name AccountId --type Keyword}
 */
@Component
public class TenantInflight {

    private static final Logger log = LoggerFactory.getLogger(TenantInflight.class);

    private final WorkflowClient client;

    /** Counts are read once per tick and reused across that tick's sources. */
    private final Map<String, Long> perTick = new HashMap<>();

    public TenantInflight(WorkflowClient client) {
        this.client = client;
    }

    /** Call at the start of each tick — the previous tick's counts are stale. */
    public void newTick() {
        perTick.clear();
    }

    public boolean hasRoom(String accountId, int cap) {
        return count(accountId) < cap;
    }

    /**
     * Counted for real, then adjusted locally as we launch: a tick that emits 40
     * runs must see the cap approaching, and Temporal's visibility index is
     * eventually consistent so it will not reflect them in time.
     */
    public void recordLaunched(String accountId) {
        perTick.merge(accountId, 1L, Long::sum);
    }

    private long count(String accountId) {
        return perTick.computeIfAbsent(accountId, this::queryRunning);
    }

    private long queryRunning(String accountId) {
        String query = "ExecutionStatus = 'Running' AND AccountId = '" + accountId + "'";
        try {
            return client.getWorkflowServiceStubs()
                    .blockingStub()
                    .countWorkflowExecutions(
                            CountWorkflowExecutionsRequest.newBuilder()
                                    .setNamespace(client.getOptions().getNamespace())
                                    .setQuery(query)
                                    .build())
                    .getCount();
        } catch (RuntimeException exception) {
            // Fail OPEN: a visibility outage should slow nobody down. The cap is
            // fairness, not safety — the real ceilings are provider quotas and
            // session capacity, and both are enforced elsewhere.
            log.warn("inflight count unavailable for {}; allowing: {}",
                    accountId, exception.toString());
            return 0L;
        }
    }
}
