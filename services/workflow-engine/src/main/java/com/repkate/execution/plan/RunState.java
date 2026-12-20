package com.repkate.execution.plan;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Everything a running plan knows: its inputs, and the output of every op that has
 * finished. Conditionals and token resolution read from here; nothing else does.
 *
 * <p>Paths are dotted and rooted at either {@code inputs} or {@code steps}:
 * {@code inputs.gstin} · {@code steps.read_mail.output.messages}. A leading
 * {@code $.} is accepted and ignored, so the compiler's {@code {ref}} form and the
 * authored {@code {{$.path}}} form both work.
 *
 * <p>Mutable by design — the interpreter records one output per op as it goes — but
 * only ever appended to, so replay rebuilds it identically.
 */
public final class RunState {

    private final Map<String, Object> inputs;
    private final Map<String, Object> outputsByOpId = new LinkedHashMap<>();

    public RunState(Map<String, Object> inputs) {
        this.inputs = inputs == null ? Map.of() : new HashMap<>(inputs);
    }

    public void record(String opId, Object output) {
        outputsByOpId.put(opId, output);
    }

    public Map<String, Object> outputs() {
        return Map.copyOf(outputsByOpId);
    }

    /**
     * Resolve a dotted path, or null if any segment is missing. Missing is not an
     * error: an unreached op has no output, and a conditional referencing it must
     * simply be false rather than blow up the run.
     */
    public Object resolve(String path) {
        List<String> segments = PathSyntax.split(path);
        if (segments.isEmpty()) {
            return null;
        }
        return switch (segments.getFirst()) {
            case "inputs" -> walk(inputs, segments.subList(1, segments.size()));
            case "steps" -> resolveStep(segments);
            default -> null;
        };
    }

    /** {@code steps.<opId>.output.<rest>} — the only shape a step path may take. */
    private Object resolveStep(List<String> segments) {
        if (segments.size() < 3 || !"output".equals(segments.get(2))) {
            return null;
        }
        Object output = outputsByOpId.get(segments.get(1));
        return walk(output, segments.subList(3, segments.size()));
    }

    private static Object walk(Object current, List<String> segments) {
        for (String segment : segments) {
            if (!(current instanceof Map<?, ?> map)) {
                return null;
            }
            current = map.get(segment);
        }
        return current;
    }
}
