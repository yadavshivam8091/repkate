package com.repkate.execution.plan.model;

import java.util.List;

/**
 * A compiled conditional. The backend lowers a workflow's {@code then}/{@code else}
 * pointers into these at publish time, so at runtime there are no branches to
 * follow — every op runs in order and a false conditional skips it.
 *
 * <p>JSON forms: {@code {"ref": "...", "equals": ...}} · {@code {"all": [...]}} ·
 * {@code {"any": [...]}} · {@code {"not": {...}}}. A null tree means unconditional.
 */
public sealed interface ConditionalNode {

    /** True when {@code ref} resolves to a value equal to {@code expected}. */
    record Leaf(String ref, Object expected) implements ConditionalNode {}

    record All(List<ConditionalNode> parts) implements ConditionalNode {}

    record Any(List<ConditionalNode> parts) implements ConditionalNode {}

    record Not(ConditionalNode part) implements ConditionalNode {}
}
