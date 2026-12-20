package com.repkate.execution.clients;

import com.repkate.execution.activities.ExecutionActivities.InteractionRequest;
import com.repkate.execution.activities.ExecutionActivities.Session;
import com.repkate.execution.activities.ExecutionActivities.SessionRequest;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.service.annotation.GetExchange;
import org.springframework.web.service.annotation.PostExchange;

/** The HTTP binding for {@link BackendPort}. See {@link ExecutorHttpClient} on why it extends the port. */
public interface BackendHttpClient extends BackendPort {

    @Override
    @GetExchange("/internal/workflows/{workflowId}/versions/{versionId}/plan")
    String fetchPlan(@PathVariable String workflowId, @PathVariable String versionId);

    @Override
    @PostExchange("/internal/sessions")
    Session startSession(@RequestBody SessionRequest request);

    @Override
    @PostExchange("/internal/interactions")
    void createInteraction(@RequestBody InteractionRequest request);
}
