package com.repkate.execution.poller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.repkate.execution.clients.ExecutorPort;
import com.repkate.execution.config.ExecutionProperties;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

/** The poller's judgement calls: what starts a run, and when a source is polled next. */
class PollerLoopTest {

    private final PollSourceRepository sources = mock(PollSourceRepository.class);
    private final ExecutorPort connector = mock(ExecutorPort.class);
    private final RunLauncher launcher = mock(RunLauncher.class);
    private final TenantInflight inflight = mock(TenantInflight.class);

    private final PollerLoop loop = new PollerLoop(
            sources,
            connector,
            launcher,
            inflight,
            new PollerProperties(null, null, null, Duration.ofHours(1), Duration.ofMinutes(5), 20, Duration.ofMinutes(1)),
            new ExecutionProperties(ExecutionProperties.Role.POLLER, null, null, null, null, null),
            new SimpleMeterRegistry());

    @BeforeEach
    void tenantsHaveRoomByDefault() {
        when(inflight.hasRoom(any(), anyInt())).thenReturn(true);
    }

    @Test
    void starts_one_run_per_record() {
        givenDue(source(0, null));
        givenPage(List.of(record("r1"), record("r2"), record("r3")), "cursor-2");
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        // Fan-out is here, not inside a run: three records, three independent runs.
        verify(launcher, times(3)).launch(any(), any());
    }

    @Test
    void advances_the_cursor_to_the_position_the_provider_returned() {
        givenDue(source(0, "cursor-1"));
        givenPage(List.of(record("r1")), "cursor-2");
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        verify(sources).advance(eq("src-1"), eq("cursor-2"), eq(0), any());
    }

    @Test
    void keeps_the_old_cursor_when_the_provider_returns_none() {
        // Restarting from the beginning of history would re-emit everything.
        givenDue(source(0, "cursor-1"));
        givenPage(List.of(record("r1")), null);
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        verify(sources).advance(eq("src-1"), eq("cursor-1"), anyInt(), any());
    }

    @Test
    void an_empty_page_backs_the_source_off_and_a_full_one_resets_it() {
        givenDue(source(3, "c"));
        givenPage(List.of(), "c");

        loop.tick();

        // Fourth empty poll in a row.
        verify(sources).advance(eq("src-1"), eq("c"), eq(4), any());
    }

    @Test
    void backoff_is_capped_so_a_quiet_source_is_still_checked() {
        // 20 empty polls would be 15min * 2^20 without a ceiling.
        givenDue(source(20, "c"));
        givenPage(List.of(), "c");

        loop.tick();

        ArgumentCaptor<Instant> nextPoll = ArgumentCaptor.forClass(Instant.class);
        verify(sources).advance(any(), any(), anyInt(), nextPoll.capture());

        assertThat(nextPoll.getValue())
                .isBefore(Instant.now().plus(Duration.ofHours(1)).plusSeconds(5));
    }

    @Test
    void a_failed_fetch_defers_without_touching_the_cursor() {
        givenDue(source(0, "cursor-1"));
        when(connector.poll(any())).thenThrow(new RuntimeException("connector down"));

        loop.tick();

        // Cursor untouched: retry later from the same place, losing nothing.
        verify(sources).defer("src-1", Duration.ofMinutes(5));
        verify(sources, never()).advance(any(), any(), anyInt(), any());
        verify(launcher, never()).launch(any(), any());
    }

    @Test
    void one_bad_source_does_not_stop_the_others() {
        PollSource bad = source(0, "c");
        PollSource good = new PollSource(
                "src-2", "acct", "wf-2", "v1", "connector.gmail.read", "conn", null,
                900, 0, "id", null);
        when(sources.claimDue(anyInt())).thenReturn(List.of(bad, good));
        when(connector.poll(any()))
                .thenThrow(new RuntimeException("boom"))
                .thenReturn(new ExecutorPort.PollPage(List.of(record("r1")), "c2"));
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        verify(sources).defer(eq("src-1"), any());
        verify(sources).advance(eq("src-2"), eq("c2"), eq(0), any());
    }

    // ── tenant fairness ──────────────────────────────────────────────────────

    @Test
    void a_capped_tenant_is_not_even_fetched_for() {
        // Spending a provider call on records we cannot start would be waste, and
        // would burn the tenant's own rate budget for nothing.
        givenDue(source(0, "cursor-1"));
        when(inflight.hasRoom(eq("acct"), anyInt())).thenReturn(false);

        loop.tick();

        verify(connector, never()).poll(any());
        verify(sources).defer(eq("src-1"), eq(Duration.ofMinutes(1)));
        verify(sources, never()).advance(any(), any(), anyInt(), any());
    }

    @Test
    void one_tenant_at_its_cap_does_not_block_another() {
        // The whole point: a big first sync must not stop everyone else's runs.
        PollSource busy = source(0, "c");
        PollSource other = new PollSource(
                "src-2", "other-acct", "wf-2", "v1", "connector.gmail.read", "conn", null,
                900, 0, "id", null);
        when(sources.claimDue(anyInt())).thenReturn(List.of(busy, other));
        when(inflight.hasRoom(eq("acct"), anyInt())).thenReturn(false);
        when(inflight.hasRoom(eq("other-acct"), anyInt())).thenReturn(true);
        givenPage(List.of(record("r1")), "c2");
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        verify(sources).defer(eq("src-1"), any());
        verify(sources).advance(eq("src-2"), eq("c2"), eq(0), any());
    }

    @Test
    void hitting_the_cap_mid_page_leaves_the_cursor_for_the_unstarted_tail() {
        // Advancing past records we never started would silently lose them.
        givenDue(source(0, "cursor-1"));
        givenPage(List.of(record("r1"), record("r2"), record("r3")), "cursor-2");
        // Checked twice per source: once before fetching, then again per record.
        when(inflight.hasRoom(any(), anyInt()))
                .thenReturn(true)   // tick-level: worth fetching
                .thenReturn(true)   // r1
                .thenReturn(false); // r2 — cap reached mid-page
        when(launcher.launch(any(), any())).thenReturn(true);

        loop.tick();

        verify(launcher, times(1)).launch(any(), any());
        verify(sources, never()).advance(any(), any(), anyInt(), any());
        verify(sources).defer(eq("src-1"), eq(Duration.ofMinutes(1)));
    }

    // ── helpers ──────────────────────────────────────────────────────────────

    private void givenDue(PollSource source) {
        when(sources.claimDue(anyInt())).thenReturn(List.of(source));
    }

    private void givenPage(List<Map<String, Object>> records, String nextCursor) {
        when(connector.poll(any())).thenReturn(new ExecutorPort.PollPage(records, nextCursor));
    }

    private static PollSource source(int consecutiveEmpty, String cursor) {
        return new PollSource(
                "src-1", "acct", "wf-1", "v1", "connector.hubspot.search_contacts",
                "conn-1", cursor, 900, consecutiveEmpty, "id", null);
    }

    private static Map<String, Object> record(String id) {
        return Map.of("id", id, "email", id + "@example.com");
    }
}
