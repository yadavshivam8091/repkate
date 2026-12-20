package com.repkate.execution.plan;

import java.util.Collection;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.regex.PatternSyntaxException;

/**
 * Evaluates a {@code logic.condition.evaluate} op — the only step type the engine
 * executes itself, because it touches nothing outside run state.
 *
 * <p>Operands arrive already resolved (the interpreter runs {@link TokenResolver}
 * first), so this is pure comparison. The result is {@code {"passed": <bool>}}, which
 * is what the compiler's lowered conditionals reference as
 * {@code steps.<id>.output.passed}.
 *
 * <p>These semantics are a port of the backend's {@code evaluate_condition}, and the
 * two must stay identical — {@code GoldenVectorTest} is the enforcement. Under
 * {@code strictTypes} (the default) a type mismatch is an error rather than a
 * coercion, because {@code "10" > "9"} is false as text and true as numbers, and
 * silently picking one is how a workflow does the wrong thing forever.
 */
public final class ConditionOps {

    private ConditionOps() {}

    /** Thrown when an operand is the wrong type for its operator under strict types. */
    public static class ConditionTypeException extends RuntimeException {
        public ConditionTypeException(String message) {
            super(message);
        }
    }

    public static Map<String, Object> evaluate(Map<String, Object> input, boolean strictTypes) {
        Object left = input.get("left");
        Object right = input.get("right");
        String operator = String.valueOf(input.get("operator"));
        return Map.of("passed", test(left, operator, right, strictTypes));
    }

    public static boolean test(Object left, String operator, Object right, boolean strict) {
        return switch (operator) {
            // Unary — right is ignored.
            case "exists" -> left != null;
            case "not_exists" -> left == null;
            case "is_empty" -> isEmpty(left);
            case "is_not_empty" -> !isEmpty(left);
            case "is_true" -> asBool(left, operator, strict);
            case "is_false" -> !asBool(left, operator, strict);

            // Equality is type-tolerant across numbers only; see Values.
            case "equals" -> Values.equal(left, right);
            case "not_equals" -> !Values.equal(left, right);

            case "contains" -> contains(left, right);
            case "not_contains" -> !contains(left, right);
            case "starts_with" -> asText(left, operator, strict)
                    .startsWith(asText(right, operator, strict));
            case "ends_with" -> asText(left, operator, strict)
                    .endsWith(asText(right, operator, strict));
            case "matches" -> matches(left, right, operator, strict);

            // Dates compare as ISO-8601 text, so lexicographic order is chronological.
            case "before" -> asText(left, operator, strict)
                    .compareTo(asText(right, operator, strict)) < 0;
            case "after" -> asText(left, operator, strict)
                    .compareTo(asText(right, operator, strict)) > 0;

            case "greater_than" -> compareNumbers(left, right, operator, strict) > 0;
            case "greater_or_equal" -> compareNumbers(left, right, operator, strict) >= 0;
            case "less_than" -> compareNumbers(left, right, operator, strict) < 0;
            case "less_or_equal" -> compareNumbers(left, right, operator, strict) <= 0;

            default -> throw new ConditionTypeException("unknown operator: " + operator);
        };
    }

    private static boolean isEmpty(Object value) {
        return switch (value) {
            case null -> true;
            case String string -> string.isEmpty();
            case Collection<?> collection -> collection.isEmpty();
            case Map<?, ?> map -> map.isEmpty();
            default -> false;
        };
    }

    private static boolean contains(Object haystack, Object needle) {
        return switch (haystack) {
            case String string -> string.contains(String.valueOf(needle));
            case Collection<?> collection -> collection.stream()
                    .anyMatch(item -> Values.equal(item, needle));
            case Map<?, ?> map -> map.containsKey(needle);
            case null, default -> throw new ConditionTypeException(
                    "contains needs text or a list on the left, got "
                            + typeName(haystack));
        };
    }

    /**
     * Regex is the one operator whose flavour differs between Java and Python; keep
     * patterns to the common subset (character classes, anchors, quantifiers) and
     * cover anything exotic with a golden vector before relying on it.
     */
    private static boolean matches(Object left, Object right, String operator, boolean strict) {
        String pattern = asText(right, operator, strict);
        try {
            return Pattern.compile(pattern).matcher(asText(left, operator, strict)).find();
        } catch (PatternSyntaxException exception) {
            throw new ConditionTypeException("invalid regex: " + pattern);
        }
    }

    private static int compareNumbers(Object left, Object right, String operator, boolean strict) {
        Integer comparison = Values.compare(
                asNumber(left, operator, strict), asNumber(right, operator, strict));
        if (comparison == null) {
            throw new ConditionTypeException(operator + " needs two numbers");
        }
        return comparison;
    }

    private static String asText(Object value, String operator, boolean strict) {
        if (value instanceof String string) {
            return string;
        }
        if (strict) {
            throw new ConditionTypeException(
                    operator + " needs text, got " + typeName(value) + ": " + value);
        }
        return value == null ? "" : String.valueOf(value);
    }

    private static Number asNumber(Object value, String operator, boolean strict) {
        // A boolean is never a magnitude, even where the language would allow it.
        if (value instanceof Boolean) {
            throw new ConditionTypeException(operator + " needs a number, got a boolean");
        }
        if (value instanceof Number number) {
            return number;
        }
        if (strict) {
            throw new ConditionTypeException(
                    operator + " needs a number, got " + typeName(value) + ": " + value);
        }
        try {
            return Double.valueOf(String.valueOf(value));
        } catch (NumberFormatException exception) {
            throw new ConditionTypeException(operator + " cannot read " + value + " as a number");
        }
    }

    private static boolean asBool(Object value, String operator, boolean strict) {
        if (value instanceof Boolean bool) {
            return bool;
        }
        if (strict) {
            throw new ConditionTypeException(
                    operator + " needs a boolean, got " + typeName(value) + ": " + value);
        }
        return Values.isTruthy(value);
    }

    private static String typeName(Object value) {
        return value == null ? "null" : value.getClass().getSimpleName();
    }
}
