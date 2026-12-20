package com.repkate.execution.health;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.Executors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * Container probes, on the JDK's own HTTP server.
 *
 * <p>Deliberately not a servlet container: this service answers exactly two paths
 * and would otherwise ship Tomcat (~10MB, ~25MB heap) to serve them. Roughly forty
 * lines is the cheaper trade.
 *
 * <pre>
 *   /health   the process is alive
 *   /ready    every role this container claims to run is actually running
 * </pre>
 *
 * <p>The distinction matters: a liveness check that returns 200 while the Temporal
 * worker is dead tells the orchestrator to leave a useless container in service.
 */
@Component
public class HealthServer {

    private static final Logger log = LoggerFactory.getLogger(HealthServer.class);

    private final int port;
    private final List<ReadinessCheck> checks;
    private HttpServer server;

    public HealthServer(
            org.springframework.core.env.Environment environment, List<ReadinessCheck> checks) {
        this.port = Integer.parseInt(environment.getProperty("repkate.health-port", "8080"));
        this.checks = checks;
    }

    /** Something a role can report on. The worker implements one; the poller another. */
    public interface ReadinessCheck {
        String name();

        boolean isReady();
    }

    /**
     * First, deliberately. If a role fails to start, the probes must already be
     * answering — otherwise the one failure they exist to report is the one they
     * cannot report.
     */
    @Order(Ordered.HIGHEST_PRECEDENCE)
    @EventListener(ApplicationReadyEvent.class)
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress(port), 0);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/health", exchange -> respond(exchange, 200, "ok"));
        server.createContext("/ready", this::readiness);
        server.start();
        log.info("health server listening on {}", port);
    }

    private void readiness(HttpExchange exchange) throws IOException {
        List<String> notReady = checks.stream()
                .filter(check -> !check.isReady())
                .map(ReadinessCheck::name)
                .toList();

        if (notReady.isEmpty()) {
            respond(exchange, 200, "ready");
            return;
        }
        respond(exchange, 503, "not ready: " + String.join(",", notReady));
    }

    private static void respond(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().add("Content-Type", "text/plain; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(bytes);
        }
    }

    @PreDestroy
    void stop() {
        if (server != null) {
            // Give in-flight probe responses a moment rather than cutting them off.
            server.stop(1);
        }
    }
}
