package com.repkate.execution.plan;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Turns an op's authored input into concrete values, so an executor never sees a
 * {@code {{...}}} token.
 *
 * <p>Two cases, and the difference matters:
 * <ul>
 *   <li><b>Whole-value</b> — {@code "{{$.steps.read.output.messages}}"} yields the
 *       referenced value with its type intact (a list stays a list).
 *   <li><b>Interpolated</b> — {@code "Hi {{$.inputs.name}}, welcome"} yields a string.
 * </ul>
 *
 * <p>Tokens do path lookup and concatenation, nothing more. No functions, no
 * arithmetic, no {@code $now()} — anything computed is a transform step. That
 * restriction is what keeps this replay-deterministic and identical to the
 * compiler's preview.
 */
public final class TokenResolver {

    private static final Pattern TOKEN = Pattern.compile("\\{\\{\\s*([^}]+?)\\s*}}");

    private TokenResolver() {}

    /** Resolve every token in an op's input map. */
    public static Map<String, Object> resolve(Map<String, Object> input, RunState state) {
        if (input == null || input.isEmpty()) {
            return Map.of();
        }
        Map<String, Object> resolved = new LinkedHashMap<>(input.size());
        input.forEach((key, value) -> resolved.put(key, resolveValue(value, state)));
        return resolved;
    }

    private static Object resolveValue(Object value, RunState state) {
        return switch (value) {
            case String string -> resolveString(string, state);
            case Map<?, ?> map -> resolveMap(map, state);
            case List<?> list -> list.stream().map(item -> resolveValue(item, state)).toList();
            case null, default -> value;
        };
    }

    private static Object resolveMap(Map<?, ?> map, RunState state) {
        Map<String, Object> resolved = new LinkedHashMap<>(map.size());
        map.forEach((key, value) -> resolved.put(String.valueOf(key), resolveValue(value, state)));
        return resolved;
    }

    private static Object resolveString(String value, RunState state) {
        Matcher matcher = TOKEN.matcher(value);
        if (!matcher.find()) {
            return value;
        }
        // A string that is exactly one token keeps the referenced value's type;
        // stringifying it here would turn a list of messages into "[...]".
        if (matcher.start() == 0 && matcher.end() == value.length()) {
            return state.resolve(matcher.group(1));
        }
        matcher.reset();
        StringBuilder out = new StringBuilder();
        while (matcher.find()) {
            Object referenced = state.resolve(matcher.group(1));
            matcher.appendReplacement(out, Matcher.quoteReplacement(asText(referenced)));
        }
        matcher.appendTail(out);
        return out.toString();
    }

    /** An unresolved reference interpolates to empty, never to the literal "null". */
    private static String asText(Object value) {
        return value == null ? "" : String.valueOf(value);
    }

    /** Every token in a string, for compile-time reference checks. */
    public static List<String> referencesIn(String value) {
        List<String> refs = new ArrayList<>();
        Matcher matcher = TOKEN.matcher(value == null ? "" : value);
        while (matcher.find()) {
            refs.add(matcher.group(1));
        }
        return refs;
    }
}
