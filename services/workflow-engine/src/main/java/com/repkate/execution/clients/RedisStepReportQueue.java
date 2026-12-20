package com.repkate.execution.clients;

import java.time.Duration;
import java.util.Map;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.connection.stream.StreamRecords;

/**
 * Redis Streams binding for {@link StepReportQueue}.
 *
 * <p>The entry shape is a CONTRACT with the backend's queue adapter, not a
 * private detail: same key naming, same three fields, same JSON body. A
 * mismatch here does not fail loudly — the consumer simply never sees the
 * message — which is why {@code RedisStepReportQueueTest} pins all of it.
 */
public class RedisStepReportQueue implements StepReportQueue {

    /** Matches the backend adapter's publish-dedupe TTL; it only has to outlive a retry window. */
    private static final Duration DEDUPE_TTL = Duration.ofHours(24);

    private final StringRedisTemplate redis;
    private final String keyPrefix;
    private final String stream;

    public RedisStepReportQueue(StringRedisTemplate redis, String keyPrefix, String stream) {
        this.redis = redis;
        this.keyPrefix = keyPrefix.replaceAll("^:+|:+$", "");
        this.stream = stream;
    }

    @Override
    public void publish(String idempotencyKey, String payloadJson) {
        String dedupeKey = keyPrefix + ":queue:idempotency:" + stream + ":" + idempotencyKey;
        // Already published by an earlier attempt of this activity; a second entry
        // would be harmless (the writer upserts) but pointless.
        if (Boolean.TRUE.equals(redis.hasKey(dedupeKey))) {
            return;
        }

        String messageId = String.valueOf(redis.opsForStream().add(StreamRecords.newRecord()
                .in(keyPrefix + ":stream:" + stream)
                .ofMap(Map.of(
                        "payload", payloadJson,
                        "idempotency_key", idempotencyKey,
                        // The consumer reads this to count delivery attempts.
                        "attempt", "0"))));

        redis.opsForValue().setIfAbsent(dedupeKey, messageId, DEDUPE_TTL);
    }
}
