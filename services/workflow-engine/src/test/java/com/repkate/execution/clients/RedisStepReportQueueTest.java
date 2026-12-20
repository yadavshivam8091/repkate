package com.repkate.execution.clients;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.RecordId;
import org.springframework.data.redis.core.StreamOperations;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

/**
 * The producer half of a cross-language contract.
 *
 * <p>The consumer is Python, in another repo. A mismatch here is SILENT — a
 * wrongly named key or a renamed field just means the consumer waits forever on
 * a stream nobody writes to — so the literal key strings and field names are
 * asserted rather than derived. The mirror assertions live in the backend's
 * ``test_run_step_reporting.py``.
 */
class RedisStepReportQueueTest {

    private static final String PREFIX = "repkate:local";
    private static final String STREAM = "runs:steps";
    private static final String STREAM_KEY = "repkate:local:stream:runs:steps";
    private static final String DEDUPE_KEY =
            "repkate:local:queue:idempotency:runs:steps:run_steps:run_1";

    private StringRedisTemplate redis;
    private StreamOperations<String, Object, Object> streams;
    private ValueOperations<String, String> values;
    private RedisStepReportQueue queue;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redis = mock(StringRedisTemplate.class);
        streams = mock(StreamOperations.class);
        values = mock(ValueOperations.class);
        when(redis.opsForStream()).thenReturn(streams);
        when(redis.opsForValue()).thenReturn(values);
        when(streams.add(any(MapRecord.class))).thenReturn(RecordId.of("1-0"));
        queue = new RedisStepReportQueue(redis, PREFIX, STREAM);
    }

    @SuppressWarnings("unchecked")
    @Test
    void publishes_the_key_and_entry_shape_the_backend_consumer_reads() {
        queue.publish("run_steps:run_1", "{\"runId\":\"run_1\",\"steps\":[]}");

        ArgumentCaptor<MapRecord<String, Object, Object>> record =
                ArgumentCaptor.forClass(MapRecord.class);
        verify(streams).add(record.capture());

        assertThat(record.getValue().getStream()).isEqualTo(STREAM_KEY);
        Map<Object, Object> fields = record.getValue().getValue();
        // Three fields, read by name on the other side.
        assertThat(fields).containsOnlyKeys("payload", "idempotency_key", "attempt");
        assertThat(fields.get("payload")).isEqualTo("{\"runId\":\"run_1\",\"steps\":[]}");
        assertThat(fields.get("idempotency_key")).isEqualTo("run_steps:run_1");
        assertThat(fields.get("attempt")).isEqualTo("0");
    }

    @Test
    void records_the_dedupe_key_the_backend_adapter_would_have_written() {
        queue.publish("run_steps:run_1", "{}");

        verify(values).setIfAbsent(eq(DEDUPE_KEY), eq("1-0"), any());
    }

    @SuppressWarnings("unchecked")
    @Test
    void a_retried_activity_does_not_publish_the_run_twice() {
        when(redis.hasKey(DEDUPE_KEY)).thenReturn(true);

        queue.publish("run_steps:run_1", "{}");

        // Temporal retries this activity freely; a second entry would mean the
        // writer redoing work for a run already reported.
        verify(streams, never()).add(any(MapRecord.class));
    }

    @Test
    void a_trailing_colon_in_the_prefix_does_not_double_up_in_the_key() {
        when(redis.hasKey(anyString())).thenReturn(false);

        new RedisStepReportQueue(redis, "repkate:local:", STREAM).publish("k", "{}");

        ArgumentCaptor<MapRecord<String, Object, Object>> record =
                ArgumentCaptor.forClass(MapRecord.class);
        verify(streams).add(record.capture());
        assertThat(record.getValue().getStream()).isEqualTo(STREAM_KEY);
    }
}
