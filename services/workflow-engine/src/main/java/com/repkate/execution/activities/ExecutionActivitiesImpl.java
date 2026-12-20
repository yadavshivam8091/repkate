package com.repkate.execution.activities;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.repkate.execution.clients.BackendPort;
import com.repkate.execution.clients.ExecutorPort;
import com.repkate.execution.clients.StepReportQueue;
import com.repkate.execution.plan.model.Op;
import java.util.Map;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;

/**
 * Where the interpreter's intent meets the network. Each method is one side effect
 * and nothing else — no branching on providers, no retry logic (Temporal owns that),
 * no error interpretation (the clients own that).
 */
@Component
public class ExecutionActivitiesImpl implements ExecutionActivities {

    private final ExecutorPort connector;
    private final ExecutorPort agent;
    private final BackendPort backend;
    private final StepReportQueue stepReports;
    private final ObjectMapper mapper;

    public ExecutionActivitiesImpl(
            @Qualifier("connectorExecutor") ExecutorPort connector,
            @Qualifier("agentExecutor") ExecutorPort agent,
            BackendPort backend,
            StepReportQueue stepReports,
            ObjectMapper mapper) {
        this.connector = connector;
        this.agent = agent;
        this.backend = backend;
        this.stepReports = stepReports;
        this.mapper = mapper;
    }

    @Override
    public String fetchPlan(String workflowId, String versionId) {
        return backend.fetchPlan(workflowId, versionId);
    }

    @Override
    public Map<String, Object> executeStep(StepRequest request) {
        return executorFor(request.executor()).execute(ExecutorPort.ExecuteRequest.from(request));
    }

    @Override
    public Session startSession(SessionRequest request) {
        return backend.startSession(request);
    }

    @Override
    public void createInteraction(InteractionRequest request) {
        backend.createInteraction(request);
    }

    /**
     * Published to the queue, not to the backend: the backend is a consumer, so a
     * report survives it being down. A serialization failure would be a bug in our
     * own record, so it is not worth retrying — the run must not die over it.
     */
    @Override
    public void reportRun(String runId, RunReport report) {
        try {
            stepReports.publish(
                    "run_steps:" + runId,
                    mapper.writeValueAsString(Map.of("runId", runId, "steps", report.steps())));
        } catch (JsonProcessingException exception) {
            throw io.temporal.failure.ApplicationFailure.newNonRetryableFailure(
                    "could not serialise step report: " + exception.getOriginalMessage(),
                    "STEP_REPORT_SERIALIZATION");
        }
    }

    /**
     * The whole routing table. It is two entries because plan.v1 already decided
     * which executor runs this op at publish time — there is no provider name and
     * no capability lookup anywhere in this service.
     */
    private ExecutorPort executorFor(String executor) {
        return Op.EXECUTOR_AGENT.equals(executor) ? agent : connector;
    }

}
