package com.repkate.execution.poller;

import com.repkate.execution.config.TemporalProperties;
import com.repkate.execution.workflow.RunWorkflow;
import io.temporal.api.enums.v1.WorkflowIdReusePolicy;
import io.temporal.client.WorkflowClient;
import io.temporal.client.WorkflowExecutionAlreadyStarted;
import io.temporal.client.WorkflowOptions;
import io.temporal.common.SearchAttributeKey;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Turns one record into one run.
 *
 * <p>Fan-out happens here and nowhere else — a poll returning ten records starts ten
 * independent workflows, rather than one run looping over them. That is what makes a
 * slow record unable to hold up the other nine, and what lets a single record's run
 * be retried, inspected, or cancelled on its own.
 */
@Component
public class RunLauncher {

    private static final Logger log = LoggerFactory.getLogger(RunLauncher.class);

    /**
     * Lets Temporal answer "how many runs does this account have going" without us
     * keeping a counter that would drift. Register it once per namespace:
     * {@code temporal operator search-attribute create --name AccountId --type Keyword}
     */
    static final SearchAttributeKey<String> ACCOUNT_ID = SearchAttributeKey.forKeyword("AccountId");

    private final WorkflowClient client;
    private final String taskQueue;

    public RunLauncher(WorkflowClient client, TemporalProperties temporal) {
        this.client = client;
        this.taskQueue = temporal.taskQueue();
    }

    /**
     * @return true if a run was started, false if this record had already been seen
     */
    public boolean launch(PollSource source, Map<String, Object> record) {
        String dedupeKey = text(record, source.dedupeKeyPath());
        if (dedupeKey == null) {
            // Without an identity we cannot tell a re-poll from a new record, and
            // starting a run anyway would duplicate work on every tick.
            log.warn("skipping record with no '{}' on source {}",
                    source.dedupeKeyPath(), source.id());
            return false;
        }

        String workflowId = "run:" + source.workflowId() + ":" + dedupeKey;
        RunWorkflow workflow = client.newWorkflowStub(
                RunWorkflow.class,
                WorkflowOptions.newBuilder()
                        .setTaskQueue(taskQueue)
                        .setWorkflowId(workflowId)
                        // Duplicate delivery becomes structurally impossible rather
                        // than something the poller has to remember to check.
                        .setWorkflowIdReusePolicy(
                                WorkflowIdReusePolicy.WORKFLOW_ID_REUSE_POLICY_REJECT_DUPLICATE)
                        .setTypedSearchAttributes(
                                io.temporal.common.SearchAttributes.newBuilder()
                                        .set(ACCOUNT_ID, source.accountId())
                                        .build())
                        .build());

        RunWorkflow.RunCommand command = new RunWorkflow.RunCommand(
                source.workflowId(),
                source.workflowVersionId(),
                // A poller-started run has no backend run row, so there is no run id
                // to send. Callbacks that need one (gates, sessions) cannot resolve
                // it — a known gap until the poller triggers runs through the backend.
                "",
                Map.of(),
                source.caseKeyPath() == null ? dedupeKey : text(record, source.caseKeyPath()),
                // The record is the trigger's OUTPUT, not workflow inputs: it is
                // readable as steps.<trigger_id>.output, matching author-time refs.
                source.capabilityRef(),
                record);

        try {
            WorkflowClient.start(workflow::run, command);
            return true;
        } catch (WorkflowExecutionAlreadyStarted alreadyStarted) {
            // The normal case for an overlapping page, not a problem: the cursor
            // moved back, or the provider returned a record we have already run.
            log.debug("record {} already has a run", workflowId);
            return false;
        }
    }

    private static String text(Map<String, Object> record, String path) {
        Object value = record.get(path);
        return value == null ? null : String.valueOf(value);
    }
}
