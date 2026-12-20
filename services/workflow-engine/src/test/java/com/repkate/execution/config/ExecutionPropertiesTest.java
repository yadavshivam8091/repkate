package com.repkate.execution.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.repkate.execution.config.ExecutionProperties.Role;
import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.springframework.boot.autoconfigure.AutoConfigurations;
import org.springframework.boot.autoconfigure.jackson.JacksonAutoConfiguration;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

/**
 * Config binding, because a mistyped key here fails at 3am rather than at build
 * time — and because the role flag is the entire difference between the two
 * deployables.
 */
class ExecutionPropertiesTest {

    private final ApplicationContextRunner runner = new ApplicationContextRunner()
            .withConfiguration(AutoConfigurations.of(JacksonAutoConfiguration.class))
            .withUserConfiguration(ClientsConfig.class);

    @Test
    void binds_service_urls_and_timeouts() {
        runner.withPropertyValues(
                        "repkate.connector-service.base-url=http://connector:8081",
                        "repkate.connector-service.request-timeout=90s",
                        "repkate.agent-service.base-url=http://agent:8082",
                        "repkate.backend.base-url=http://backend:8000")
                .run(context -> {
                    ExecutionProperties properties = context.getBean(ExecutionProperties.class);

                    assertThat(properties.connectorService().baseUrl())
                            .isEqualTo("http://connector:8081");
                    assertThat(properties.connectorService().requestTimeout())
                            .isEqualTo(Duration.ofSeconds(90));
                    assertThat(properties.agentService().baseUrl()).isEqualTo("http://agent:8082");
                });
    }

    @Test
    void timeouts_have_defaults_so_a_missing_key_is_not_an_infinite_wait() {
        runner.withPropertyValues(
                        "repkate.connector-service.base-url=http://connector:8081",
                        "repkate.agent-service.base-url=http://agent:8082",
                        "repkate.backend.base-url=http://backend:8000")
                .run(context -> {
                    ExecutionProperties properties = context.getBean(ExecutionProperties.class);

                    assertThat(properties.connectorService().connectTimeout())
                            .isEqualTo(Duration.ofSeconds(5));
                    assertThat(properties.connectorService().requestTimeout())
                            .isEqualTo(Duration.ofMinutes(2));
                });
    }

    @Test
    void the_role_gates_each_half_of_the_jar() {
        assertThat(Role.ENGINE.runsEngine()).isTrue();
        assertThat(Role.ENGINE.runsPoller()).isFalse();

        assertThat(Role.POLLER.runsPoller()).isTrue();
        assertThat(Role.POLLER.runsEngine()).isFalse();

        // Local development runs both in one process.
        assertThat(Role.BOTH.runsEngine()).isTrue();
        assertThat(Role.BOTH.runsPoller()).isTrue();
    }

    @Test
    void an_unset_role_runs_everything() {
        // Missing config should start a working dev process, not a silent no-op.
        assertThat(new ExecutionProperties(null, null, null, null, null, null).role())
                .isEqualTo(Role.BOTH);
    }

    @Test
    void the_three_clients_are_wired_as_distinct_beans() {
        runner.withPropertyValues(
                        "repkate.connector-service.base-url=http://connector:8081",
                        "repkate.agent-service.base-url=http://agent:8082",
                        "repkate.backend.base-url=http://backend:8000")
                .run(context -> {
                    assertThat(context).hasNotFailed();
                    // Two executors of the same type, told apart by qualifier.
                    assertThat(context.getBeansOfType(
                                    com.repkate.execution.clients.ExecutorPort.class))
                            .containsOnlyKeys("connectorExecutor", "agentExecutor");
                    assertThat(context)
                            .hasSingleBean(com.repkate.execution.clients.BackendPort.class);
                });
    }
}
