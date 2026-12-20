package com.repkate.execution.config;

import io.temporal.client.WorkflowClient;
import io.temporal.serviceclient.WorkflowServiceStubs;
import io.temporal.serviceclient.WorkflowServiceStubsOptions;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * The Temporal client. Both roles need it — the engine to serve task queues, the
 * poller to start runs — so it is wired here rather than in either role's config.
 */
@Configuration
@EnableConfigurationProperties(TemporalProperties.class)
public class TemporalConfig {

    @Bean(destroyMethod = "shutdown")
    WorkflowServiceStubs workflowServiceStubs(
            TemporalProperties properties, com.uber.m3.tally.Scope metricsScope) {
        return WorkflowServiceStubs.newServiceStubs(
                WorkflowServiceStubsOptions.newBuilder()
                        .setTarget(properties.address())
                        // Gives us task-queue latency, poll counts and worker
                        // saturation without instrumenting anything ourselves.
                        .setMetricsScope(metricsScope)
                        .build());
    }

    @Bean
    WorkflowClient workflowClient(WorkflowServiceStubs stubs, TemporalProperties properties) {
        return WorkflowClient.newInstance(
                stubs,
                io.temporal.client.WorkflowClientOptions.newBuilder()
                        .setNamespace(properties.namespace())
                        .build());
    }
}
