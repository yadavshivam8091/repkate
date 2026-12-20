package com.repkate.execution.poller;

import com.repkate.execution.clients.ExecutorPort;
import com.repkate.execution.config.ExecutionProperties;
import com.repkate.execution.health.HealthServer;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.annotation.PreDestroy;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/**
 * Claim due sources, fetch a page, start one run per record, advance the cursor.
 *
 * <p>Four things worth knowing:
 *
 * <ul>
 *   <li>Several poller containers may run this at once — {@code SKIP LOCKED} in the
 *       claim query is the whole coordination story.
 *   <li>The cursor advances only past records we actually emitted, so a crash
 *       mid-batch re-fetches rather than skips, and the dedupe key absorbs the overlap.
 *   <li>Most polls find nothing, so an empty page backs the source off — that is
 *       where the real load reduction comes from, not from a bigger tick interval.
 *   <li>Grep this class for a provider name and find none: the connector service
 *       decides how anything is paged.
 * </ul>
 */
@Component
public class PollerLoop implements HealthServer.ReadinessCheck {

    private static final Logger log = LoggerFactory.getLogger(PollerLoop.class);

    private final PollSourceRepository sources;
    private final ExecutorPort connector;
    private final RunLauncher launcher;
    private final TenantInflight inflight;
    private final PollerProperties properties;
    private final boolean enabled;

    private final Counter pagesFetched;
    private final Counter runsStarted;
    private final Counter fetchFailures;
    private final Counter tenantThrottled;

    private ScheduledExecutorService scheduler;
    private volatile boolean running;

    public PollerLoop(
            PollSourceRepository sources,
            @Qualifier("connectorExecutor") ExecutorPort connector,
            RunLauncher launcher,
            TenantInflight inflight,
            PollerProperties properties,
            ExecutionProperties execution,
            MeterRegistry metrics) {

        this.sources = sources;
        this.connector = connector;
        this.launcher = launcher;
        this.inflight = inflight;
        this.properties = properties;
        this.enabled = execution.role().runsPoller();

        this.pagesFetched = metrics.counter("repkate.poller.pages");
        this.runsStarted = metrics.counter("repkate.poller.runs.started");
        this.fetchFailures = metrics.counter("repkate.poller.fetch.failures");
        this.tenantThrottled = metrics.counter("repkate.poller.tenant.throttled");
    }

    @EventListener(ApplicationReadyEvent.class)
    void start() {
        if (!enabled) {
            log.info("poller role disabled; not claiming any sources");
            return;
        }
        scheduler = Executors.newSingleThreadScheduledExecutor(
                Thread.ofVirtual().name("poller-tick").factory());
        long period = properties.tickInterval().toMillis();
        scheduler.scheduleWithFixedDelay(this::tickSafely, period, period, TimeUnit.MILLISECONDS);
        running = true;
        log.info("poller started, tick every {}", properties.tickInterval());
    }

    /** One bad tick must not kill the schedule — that is silent death. */
    private void tickSafely() {
        try {
            tick();
        } catch (Exception exception) {
            log.error("poller tick failed", exception);
        }
    }

    void tick() {
        inflight.newTick();
        List<PollSource> due = sources.claimDue(properties.batchSize());
        for (PollSource source : due) {
            // Fairness before fetching, not after: a saturated tenant should not
            // even spend a provider call, and the cursor must stay put so the
            // records are picked up once there is room.
            if (!inflight.hasRoom(source.accountId(), properties.maxInflightPerTenant())) {
                tenantThrottled.increment();
                log.debug("tenant {} at inflight cap; deferring source {}",
                        source.accountId(), source.id());
                sources.defer(source.id(), properties.tenantBackoff());
                continue;
            }
            pollOne(source);
        }
    }

    private void pollOne(PollSource source) {
        ExecutorPort.PollPage page;
        try {
            page = connector.poll(new ExecutorPort.PollRequest(
                    source.capabilityRef(),
                    source.connectionId(),
                    source.cursor(),
                    properties.pageSize()));
        } catch (RuntimeException exception) {
            // Leave the cursor alone and try again later, from the same place.
            fetchFailures.increment();
            log.warn("fetch failed for source {}: {}", source.id(), exception.toString());
            sources.defer(source.id(), properties.failureBackoff());
            return;
        }

        pagesFetched.increment();
        List<Map<String, Object>> records = page.records() == null ? List.of() : page.records();

        int started = 0;
        List<Map<String, Object>> emitted = new java.util.ArrayList<>();
        for (Map<String, Object> record : records) {
            // Re-checked per record: one page can carry a tenant past its cap.
            if (!inflight.hasRoom(source.accountId(), properties.maxInflightPerTenant())) {
                tenantThrottled.increment();
                break;
            }
            if (launcher.launch(source, record)) {
                started++;
                inflight.recordLaunched(source.accountId());
            }
            emitted.add(record);
        }
        runsStarted.increment(started);

        // Stopping early at the cap means the cursor must NOT move past what we
        // emitted, or the unstarted tail is lost. Re-fetching them next tick is
        // free — REJECT_DUPLICATE makes the overlap a no-op.
        boolean partial = emitted.size() < records.size();
        if (partial) {
            sources.defer(source.id(), properties.tenantBackoff());
            return;
        }

        int consecutiveEmpty = records.isEmpty() ? source.consecutiveEmpty() + 1 : 0;
        // A provider that returned no new position keeps the one we had, rather than
        // restarting from the beginning of history on the next tick.
        String cursor = page.nextCursor() == null ? source.cursor() : page.nextCursor();

        sources.advance(source.id(), cursor, consecutiveEmpty, nextPollAt(source, consecutiveEmpty));
    }

    /**
     * Doubling backoff for quiet sources, capped. A source polled every 15 minutes
     * that has been silent all week costs a fraction of what it otherwise would,
     * and still gets checked within the cap.
     */
    private Instant nextPollAt(PollSource source, int consecutiveEmpty) {
        Duration base = Duration.ofSeconds(source.intervalSec());
        if (consecutiveEmpty == 0) {
            return Instant.now().plus(base);
        }
        // Shift rather than pow, and cap the exponent so it cannot overflow.
        long multiplier = 1L << Math.min(consecutiveEmpty, 10);
        Duration backedOff = base.multipliedBy(multiplier);
        Duration capped = backedOff.compareTo(properties.maxEmptyBackoff()) > 0
                ? properties.maxEmptyBackoff()
                : backedOff;
        return Instant.now().plus(capped);
    }

    @PreDestroy
    void stop() {
        running = false;
        if (scheduler != null) {
            scheduler.shutdown();
        }
    }

    @Override
    public String name() {
        return "poller";
    }

    @Override
    public boolean isReady() {
        return !enabled || running;
    }
}
