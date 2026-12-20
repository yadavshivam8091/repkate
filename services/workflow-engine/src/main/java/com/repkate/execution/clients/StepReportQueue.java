package com.repkate.execution.clients;

/**
 * Where a finished run's steps go. The engine is the producer and the backend is
 * a consumer, so a report outlives the backend being down — it waits in the
 * queue instead of failing here.
 *
 * <p>Transport-agnostic on purpose: {@link RedisStepReportQueue} is the Redis
 * Streams binding, and moving to Kafka or SQS means another implementation of
 * this interface and nothing else.
 */
public interface StepReportQueue {

    /**
     * Publish one run's step report.
     *
     * @param idempotencyKey deduped by the broker; one run reports once, even if
     *                       the activity is retried
     * @param payloadJson    the message body the consumer deserialises
     */
    void publish(String idempotencyKey, String payloadJson);
}
