package com.repkate.execution.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.repkate.execution.clients.BackendHttpClient;
import com.repkate.execution.clients.BackendPort;
import com.repkate.execution.clients.ExecutorHttpClient;
import com.repkate.execution.clients.ExecutorPort;
import com.repkate.execution.clients.ExecutorError;
import com.repkate.execution.clients.ExecutorErrors;
import java.io.IOException;
import java.net.http.HttpClient;
import java.util.concurrent.Executors;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.support.RestClientAdapter;
import org.springframework.web.service.invoker.HttpServiceProxyFactory;

/**
 * Builds the three clients. Spring generates the implementations from the
 * {@code @HttpExchange} interfaces, so there is no hand-written HTTP code here —
 * only the shared policy: timeouts, the service token, and turning an error
 * response into the right kind of Temporal failure.
 */
@Configuration
@EnableConfigurationProperties({ExecutionProperties.class,
        com.repkate.execution.poller.PollerProperties.class})
public class ClientsConfig {

    /** Two beans, same type — each activity injects the one it needs by qualifier. */
    @Bean
    ExecutorPort connectorExecutor(ExecutionProperties properties, ObjectMapper mapper) {
        return proxy(properties.connectorService(), tokenFor(properties.connectorService(), properties), mapper,
                ExecutorHttpClient.class);
    }

    @Bean
    ExecutorPort agentExecutor(ExecutionProperties properties, ObjectMapper mapper) {
        return proxy(properties.agentService(), tokenFor(properties.agentService(), properties), mapper,
                ExecutorHttpClient.class);
    }

    @Bean
    BackendPort backend(ExecutionProperties properties, ObjectMapper mapper) {
        return proxy(properties.backend(), tokenFor(properties.backend(), properties), mapper,
                BackendHttpClient.class);
    }

    /** The callee's own token when it declares one, else the shared default. */
    private static String tokenFor(ExecutionProperties.Service service, ExecutionProperties properties) {
        String token = service.token();
        return token == null || token.isBlank() ? properties.serviceToken() : token;
    }

    private <T> T proxy(
            ExecutionProperties.Service service,
            String serviceToken,
            ObjectMapper mapper,
            Class<T> clientType) {

        RestClient restClient = RestClient.builder()
                .baseUrl(service.baseUrl())
                .requestFactory(requestFactory(service))
                .defaultHeaders(headers -> {
                    if (serviceToken != null && !serviceToken.isBlank()) {
                        headers.setBearerAuth(serviceToken);
                    }
                })
                // Every non-2xx becomes a typed Temporal failure right here, so no
                // call site ever inspects a status code.
                .defaultStatusHandler(
                        status -> status.value() >= 300,
                        (request, response) -> {
                            throw ExecutorErrors.toFailure(readError(response, mapper));
                        })
                .build();

        return HttpServiceProxyFactory
                .builderFor(RestClientAdapter.create(restClient))
                .build()
                .createClient(clientType);
    }

    private static ExecutorError readError(
            org.springframework.http.client.ClientHttpResponse response, ObjectMapper mapper) {
        try {
            byte[] body = response.getBody().readAllBytes();
            // Prefer the executor's own classification: it knows a Slack 429 means
            // "wait" and a 403 means "stop". The status is only a fallback.
            var node = mapper.readTree(body);
            if (node != null && node.hasNonNull("kind")) {
                return ExecutorErrors.of(
                        node.path("kind").asText(),
                        node.path("message").asText(""),
                        node.hasNonNull("retry_after_sec") ? node.get("retry_after_sec").asLong() : null);
            }
            return ExecutorErrors.fromStatus(
                    response.getStatusCode().value(), new String(body, java.nio.charset.StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException exception) {
            return ExecutorErrors.fromStatus(statusOrZero(response));
        }
    }

    private static int statusOrZero(org.springframework.http.client.ClientHttpResponse response) {
        try {
            return response.getStatusCode().value();
        } catch (IOException exception) {
            return 0;
        }
    }

    /** JDK client on virtual threads: a step call is almost all waiting. */
    private static JdkClientHttpRequestFactory requestFactory(ExecutionProperties.Service service) {
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(
                HttpClient.newBuilder()
                        // Pinned to 1.1: the default sends `Connection: Upgrade, h2c`,
                        // and an h11 server (uvicorn) reads that as an upgrade request
                        // and discards the body — the callee sees no payload at all.
                        .version(HttpClient.Version.HTTP_1_1)
                        .connectTimeout(service.connectTimeout())
                        .executor(Executors.newVirtualThreadPerTaskExecutor())
                        .build());
        factory.setReadTimeout(service.requestTimeout());
        return factory;
    }
}
