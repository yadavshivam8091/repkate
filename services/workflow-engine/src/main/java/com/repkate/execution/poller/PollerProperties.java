package com.repkate.execution.poller;

import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * @param tickInterval    how often to look for due sources — not how often any one
 *                        source is polled, which is its own {@code interval_sec}
 * @param batchSize       sources claimed per tick
 * @param pageSize        records requested per fetch
 * @param maxEmptyBackoff ceiling on the quiet-source backoff, so a source that has
 *                        been silent for days still gets checked eventually
 * @param failureBackoff  how long to wait after a failed fetch before retrying
 * @param maxInflightPerTenant runs one account may have going at once. Fairness,
 *                        not safety: it stops one tenant's first sync from filling
 *                        the queue ahead of everyone else. Provider quotas and
 *                        session capacity are the real ceilings, enforced elsewhere.
 * @param tenantBackoff   how long to leave a capped tenant's source alone
 */
@ConfigurationProperties(prefix = "repkate.poller")
public record PollerProperties(
        Duration tickInterval,
        Integer batchSize,
        Integer pageSize,
        Duration maxEmptyBackoff,
        Duration failureBackoff,
        Integer maxInflightPerTenant,
        Duration tenantBackoff) {

    public PollerProperties {
        tickInterval = tickInterval == null ? Duration.ofSeconds(30) : tickInterval;
        batchSize = batchSize == null ? 100 : batchSize;
        pageSize = pageSize == null ? 100 : pageSize;
        maxEmptyBackoff = maxEmptyBackoff == null ? Duration.ofHours(1) : maxEmptyBackoff;
        failureBackoff = failureBackoff == null ? Duration.ofMinutes(5) : failureBackoff;
        maxInflightPerTenant = maxInflightPerTenant == null ? 20 : maxInflightPerTenant;
        tenantBackoff = tenantBackoff == null ? Duration.ofMinutes(1) : tenantBackoff;
    }
}
