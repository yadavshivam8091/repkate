package com.repkate.execution.clients;

import java.util.Map;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.service.annotation.PostExchange;

/**
 * The HTTP binding for {@link ExecutorPort}. Spring generates the implementation
 * from these annotations — no client code to write or test.
 *
 * <p>It extends the port rather than replacing it, so the transport-agnostic
 * interface stays free of HTTP vocabulary and a future gRPC implementation has
 * something clean to implement.
 */
public interface ExecutorHttpClient extends ExecutorPort {

    @Override
    @PostExchange("/v1/execute")
    Map<String, Object> execute(@RequestBody ExecuteRequest request);

    @Override
    @PostExchange("/v1/poll")
    PollPage poll(@RequestBody PollRequest request);
}
