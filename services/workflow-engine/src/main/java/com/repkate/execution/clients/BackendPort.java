package com.repkate.execution.clients;

import com.repkate.execution.activities.ExecutionActivities.InteractionRequest;
import com.repkate.execution.activities.ExecutionActivities.Session;
import com.repkate.execution.activities.ExecutionActivities.SessionRequest;

/**
 * What the engine needs from the backend. Transport-agnostic; see
 * {@link BackendHttpClient} for the HTTP binding.
 *
 * <p>Note what is absent: any database access. The backend owns its schema, the
 * vault, and the Docker socket — the engine asks, it never reaches in.
 */
public interface BackendPort {

    /**
     * The compiled plan as raw JSON, version-pinned. Raw so the sealed conditional
     * tree is read only by {@code PlanParser}, never by a serializer that would have
     * to guess at its shape.
     */
    String fetchPlan(String workflowId, String versionId);

    /**
     * Ask the backend to start a session container. Returns once it is accepted —
     * the container's actual work is reported later by signal.
     */
    Session startSession(SessionRequest request);

    /** Record the question a human must answer, so the gate appears in the UI. */
    void createInteraction(InteractionRequest request);

}
