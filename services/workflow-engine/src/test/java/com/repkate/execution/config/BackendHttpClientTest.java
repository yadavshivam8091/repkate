package com.repkate.execution.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.repkate.execution.activities.ExecutionActivities.InteractionRequest;
import com.repkate.execution.clients.BackendPort;


import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * The backend binding against a real socket. Mocking the client would have proved
 * nothing here: the bug these cover was Spring sending an empty body, which only a
 * server that reads the bytes can see.
 */
class BackendHttpClientTest {

    private HttpServer server;
    private final AtomicReference<String> lastBody = new AtomicReference<>();
    private final AtomicReference<String> lastPath = new AtomicReference<>();
    private BackendPort backend;

    @BeforeEach
    void setUp() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", exchange -> {
            lastPath.set(exchange.getRequestURI().getPath());
            lastBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            byte[] response = "{\"id\":\"sess-1\",\"ttlSec\":60}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.start();

        ExecutionProperties properties = properties("http://127.0.0.1:" + server.getAddress().getPort());
        backend = new ClientsConfig().backend(properties, new ObjectMapper());
    }

    @AfterEach
    void tearDown() {
        server.stop(0);
    }

    @Test
    void createInteraction_sends_the_gate_payload() {
        backend.createInteraction(new InteractionRequest("run_1", "approve", Map.of("title", "ok?")));

        assertThat(lastPath.get()).isEqualTo("/internal/interactions");
        // An empty body here means the gate never reaches a human and the run parks
        // until its 7-day timeout.
        assertThat(lastBody.get())
                .contains("\"runId\":\"run_1\"")
                .contains("\"opId\":\"approve\"")
                .contains("\"title\":\"ok?\"");
    }

    @Test
    void fetchPlan_uses_the_version_pinned_path() {
        backend.fetchPlan("wf_1", "v_1");

        assertThat(lastPath.get()).isEqualTo("/internal/workflows/wf_1/versions/v_1/plan");
    }

    private static ExecutionProperties properties(String baseUrl) {
        ExecutionProperties.Service service = new ExecutionProperties.Service(
                baseUrl, Duration.ofSeconds(2), Duration.ofSeconds(5), null);
        return new ExecutionProperties(
                ExecutionProperties.Role.ENGINE, service, service, service, "token", null);
    }
}
