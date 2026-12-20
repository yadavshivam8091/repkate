package com.repkate.execution.config;

import com.repkate.execution.clients.RedisStepReportQueue;
import com.repkate.execution.clients.StepReportQueue;
import io.lettuce.core.RedisURI;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;

/**
 * The step-report queue. Built here rather than by Spring Boot's Redis
 * autoconfiguration because the URL is one {@code repkate.*} property alongside
 * every other dependency, not a separate {@code spring.data.redis} block.
 */
@Configuration
public class QueueConfig {

    private static final Logger log = LoggerFactory.getLogger(QueueConfig.class);

    @Bean
    StepReportQueue stepReportQueue(ExecutionProperties properties) {
        ExecutionProperties.StepReportQueue settings = properties.stepReportQueue();
        if (!settings.enabled()) {
            // Runs still execute; their steps just are not recorded anywhere.
            log.warn("step-report queue URL is not set — finished runs will report no steps");
            return (idempotencyKey, payload) -> {};
        }

        RedisURI uri = RedisURI.create(settings.url());
        RedisStandaloneConfiguration standalone =
                new RedisStandaloneConfiguration(uri.getHost(), uri.getPort());
        standalone.setDatabase(uri.getDatabase());
        if (uri.getCredentialsProvider() != null) {
            io.lettuce.core.RedisCredentials credentials =
                    uri.getCredentialsProvider().resolveCredentials().block();
            if (credentials != null && credentials.getPassword() != null) {
                standalone.setUsername(credentials.getUsername());
                standalone.setPassword(credentials.getPassword());
            }
        }

        LettuceConnectionFactory factory = new LettuceConnectionFactory(standalone);
        factory.afterPropertiesSet();

        log.info("step-report queue ready on stream '{}:stream:{}'",
                settings.keyPrefix(), settings.stream());
        return new RedisStepReportQueue(
                new StringRedisTemplate(factory), settings.keyPrefix(), settings.stream());
    }
}
