package com.repkate.execution.config;

import com.uber.m3.tally.RootScopeBuilder;
import com.uber.m3.tally.Scope;
import com.uber.m3.util.Duration;
import io.micrometer.core.instrument.MeterRegistry;
import io.temporal.common.reporter.MicrometerClientStatsReporter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * Metrics are pushed (OTLP), never scraped, so this service still listens on no
 * port. Grafana Cloud's endpoint and credentials come from config.
 *
 * <p>The valuable half is free: Temporal's SDK already reports task-queue latency,
 * poll counts, activity outcomes and worker saturation. Wiring its scope to
 * Micrometer gives us the numbers that answer "is a run waiting because we are
 * slow, or because nothing is polling" without instrumenting anything ourselves.
 *
 * <p>Never add a meter inside workflow code — replay would re-execute it and
 * inflate the count. Metrics belong in activities and the poller.
 */
@Configuration
public class MetricsConfig {

    @Bean
    Scope temporalMetricsScope(MeterRegistry registry) {
        return new RootScopeBuilder()
                .reporter(new MicrometerClientStatsReporter(registry))
                // How often the SDK flushes into Micrometer; Micrometer's own OTLP
                // step controls what actually leaves the process.
                .reportEvery(Duration.ofSeconds(10L));
    }
}
