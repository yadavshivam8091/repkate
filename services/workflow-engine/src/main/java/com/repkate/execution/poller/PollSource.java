package com.repkate.execution.poller;

/**
 * One thing to poll: a workflow's poll trigger, its cursor, and its cadence.
 *
 * <p>Mirrors {@code docs/poll-source-contract.sql}. Note what is absent — a
 * provider name, an endpoint, a page size. The poller sends {@code capabilityRef}
 * to the connector service and gets records back; how a given provider pages is
 * that service's problem.
 *
 * @param cursor        opaque: a page token for one provider, a timestamp for another
 * @param dedupeKeyPath where in a record to find its identity, so a re-poll of the
 *                      same record starts no second run
 */
public record PollSource(
        String id,
        String accountId,
        String workflowId,
        String workflowVersionId,
        String capabilityRef,
        String connectionId,
        String cursor,
        int intervalSec,
        int consecutiveEmpty,
        String dedupeKeyPath,
        String caseKeyPath) {}
