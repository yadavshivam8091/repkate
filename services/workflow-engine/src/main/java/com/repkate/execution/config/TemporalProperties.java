package com.repkate.execution.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Temporal connection and worker sizing.
 *
 * <p>{@code agentTaskQueue} is not polled by this service. It is where the Python
 * agent runner listens, and the only reason the engine knows the name is that it
 * starts {@code AgentRunWorkflow} there as a child. A queue of its own keeps a
 * minutes-long model call from starving ordinary connector steps.
 *
 * <p>The worker knobs are the answer to "how much can one engine container handle":
 * change them, or add a container. Nothing sheds load in code — a worker only
 * receives what it polls for, so a busy engine simply polls less and tasks wait in
 * Temporal.
 */
@ConfigurationProperties(prefix = "temporal")
public record TemporalProperties(
        String address, String namespace, String taskQueue, String agentTaskQueue, Worker worker) {

    public TemporalProperties {
        address = address == null ? "localhost:7233" : address;
        namespace = namespace == null ? "default" : namespace;
        taskQueue = taskQueue == null ? "workflow" : taskQueue;
        agentTaskQueue = agentTaskQueue == null ? "agent" : agentTaskQueue;
        worker = worker == null ? new Worker(null, null, null) : worker;
    }

    /**
     * @param maxConcurrentWorkflowTasks how many runs advance at once. Cheap work —
     *                                   evaluating conditionals and resolving tokens.
     * @param maxConcurrentActivities    how many step calls are in flight. These are
     *                                   almost entirely waiting on a provider, so
     *                                   this can be high.
     * @param workflowCacheSize          paused runs kept warm. Eviction is not a
     *                                   loss: an evicted run replays from history
     *                                   when its next event arrives.
     */
    public record Worker(
            Integer maxConcurrentWorkflowTasks,
            Integer maxConcurrentActivities,
            Integer workflowCacheSize) {

        public Worker {
            maxConcurrentWorkflowTasks =
                    maxConcurrentWorkflowTasks == null ? 40 : maxConcurrentWorkflowTasks;
            maxConcurrentActivities = maxConcurrentActivities == null ? 200 : maxConcurrentActivities;
            workflowCacheSize = workflowCacheSize == null ? 1000 : workflowCacheSize;
        }
    }
}
