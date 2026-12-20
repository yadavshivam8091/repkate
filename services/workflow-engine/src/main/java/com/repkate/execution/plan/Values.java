package com.repkate.execution.plan;

import java.math.BigDecimal;

/**
 * Value semantics shared by conditionals and condition ops.
 *
 * <p>The reason this exists: JSON has one number type and Java has six. A fit score
 * deserialized as {@code Integer 84} must equal the compiler's {@code 84}, and must
 * be greater than a threshold that arrived as {@code Double 70.0}. Comparing with
 * {@code Object.equals} would silently say no. Every cross-type numeric case here is
 * pinned by a golden vector.
 */
public final class Values {

    private Values() {}

    /** Numbers compare by value across types; everything else by {@code equals}. */
    public static boolean equal(Object left, Object right) {
        if (left == null || right == null) {
            return left == null && right == null;
        }
        if (left instanceof Number a && right instanceof Number b) {
            return toDecimal(a).compareTo(toDecimal(b)) == 0;
        }
        return left.equals(right);
    }

    /**
     * {@code left <=> right} for numbers, or lexicographic for strings.
     * Returns null when the pair is not comparable — the caller decides what an
     * incomparable comparison means (for us: false, never an exception).
     */
    public static Integer compare(Object left, Object right) {
        if (left instanceof Number a && right instanceof Number b) {
            return toDecimal(a).compareTo(toDecimal(b));
        }
        if (left instanceof String a && right instanceof String b) {
            return a.compareTo(b);
        }
        return null;
    }

    /** Absent, false, empty string, and empty collection are all falsy. */
    public static boolean isTruthy(Object value) {
        return switch (value) {
            case null -> false;
            case Boolean bool -> bool;
            case String string -> !string.isEmpty();
            case Number number -> toDecimal(number).signum() != 0;
            case java.util.Collection<?> collection -> !collection.isEmpty();
            case java.util.Map<?, ?> map -> !map.isEmpty();
            default -> true;
        };
    }

    private static BigDecimal toDecimal(Number number) {
        return switch (number) {
            case BigDecimal decimal -> decimal;
            case Integer i -> BigDecimal.valueOf(i.longValue());
            case Long l -> BigDecimal.valueOf(l);
            case java.math.BigInteger big -> new BigDecimal(big);
            // Doubles route through their shortest exact string so 0.1 stays 0.1
            // rather than becoming 0.1000000000000000055511151231257827.
            default -> new BigDecimal(number.toString());
        };
    }
}
