package com.repkate.execution.config;

import com.repkate.execution.activities.ExecutionActivities;
import com.repkate.execution.workflow.RunWorkflow;
import com.repkate.execution.workflow.RunWorkflowImpl;
import io.temporal.client.WorkflowClient;
import io.temporal.worker.WorkerFactory;
import io.temporal.worker.WorkerFactoryOptions;
import io.temporal.worker.WorkerOptions;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.event.EventListener;

/**
 * Starts the Temporal worker, but only when this container runs the engine role. A
 * poller container builds none of this and never polls a task queue.
 *
 * <p>Registering {@link RunWorkflowImpl} once is the whole workflow catalogue —
 * every workflow a customer builds is data that this one class interprets.
 */
@Configuration
public class WorkerConfig implements com.repkate.execution.health.HealthServer.ReadinessCheck {

    private static final Logger log = LoggerFactory.getLogger(WorkerConfig.class);

    private final WorkerFactory factory;
    private final boolean enabled;
    private final String taskQueue;
    private volatile boolean started;

    public WorkerConfig(
            WorkflowClient client,
            TemporalProperties temporal,
            ExecutionProperties execution,
            ExecutionActivities activities) {

        this.enabled = execution.role().runsEngine();
        this.taskQueue = temporal.taskQueue();
        TemporalProperties.Worker sizing = temporal.worker();

        // Cache size belongs to the FACTORY, not the worker: it bounds how many
        // paused runs stay warm across every queue this process serves.
        this.factory = WorkerFactory.newInstance(
                client,
                WorkerFactoryOptions.newBuilder()
                        .setWorkflowCacheSize(sizing.workflowCacheSize())
                        .build());

        if (!enabled) {
            return;
        }
        io.temporal.worker.Worker worker = factory.newWorker(
                taskQueue,
                WorkerOptions.newBuilder()
                        .setMaxConcurrentWorkflowTaskExecutionSize(sizing.maxConcurrentWorkflowTasks())
                        .setMaxConcurrentActivityExecutionSize(sizing.maxConcurrentActivities())
                        .build());

        // A factory rather than the type, because the interpreter needs one piece of
        // configuration — where the agent runner listens — and a workflow cannot be
        // injected into.
        String agentTaskQueue = temporal.agentTaskQueue();
        worker.registerWorkflowImplementationFactory(
                RunWorkflow.class, () -> new RunWorkflowImpl(agentTaskQueue), RunWorkflowImpl.OPTIONS);
        worker.registerActivitiesImplementations(activities);
    }

    /** Started once the context is ready, so no task arrives before its wiring does. */
    @EventListener(ApplicationReadyEvent.class)
    void start() {
        if (!enabled) {
            log.info("engine role disabled; not polling any task queue");
            return;
        }
        try {
            factory.start();
            started = true;
            log.info("engine worker started on task queue '{}'", taskQueue);
        } catch (RuntimeException exception) {
            // Deliberately not fatal. Dying here would kill the process before the
            // probes can say WHY, leaving an orchestrator to guess from a crash
            // loop. Staying up with /ready failing is the legible version, and it
            // is the state the readiness check exists for.
            log.error("engine worker failed to start; /ready will report not ready", exception);
        }
    }

    /** Finishes in-flight tasks instead of dropping them mid-step. */
    @PreDestroy
    void stop() {
        started = false;
        factory.shutdown();
    }

    @Override
    public String name() {
        return "engine-worker";
    }

    /**
     * A container that claims the engine role but is not polling is not ready, even
     * though the process is alive — that is precisely the state a liveness-only probe
     * would hide.
     */
    @Override
    public boolean isReady() {
        return !enabled || (started && !factory.isShutdown());
    }
}
