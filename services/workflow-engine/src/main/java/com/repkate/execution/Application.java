package com.repkate.execution;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * One jar, two deployables. {@code REPKATE_ROLE} decides which beans start:
 *
 * <pre>
 *   engine   the Temporal workflow worker — runs plans
 *   poller   claims due poll sources and starts runs
 *   both     local development
 * </pre>
 *
 * They share a repo because they share the Temporal client, the connector client,
 * and the plan models — not because they scale together. In production they run as
 * separate containers off the same image.
 */
@SpringBootApplication
public class Application {

    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }
}
