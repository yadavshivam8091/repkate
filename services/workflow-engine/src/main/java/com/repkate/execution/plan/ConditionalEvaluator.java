package com.repkate.execution.plan;

import com.repkate.execution.plan.model.ConditionalNode;

/**
 * Decides whether an op runs. Pure and total: no I/O, no clock, no exceptions —
 * an unresolvable reference is simply not equal to what was expected.
 *
 * <p>This is half of the plan.v1 contract; the backend's compiler owns the other
 * half. {@code GoldenVectorTest} is what keeps them agreeing.
 */
public final class ConditionalEvaluator {

    private ConditionalEvaluator() {}

    /** A null tree means unconditional. */
    public static boolean isSatisfied(ConditionalNode conditional, RunState state) {
        if (conditional == null) {
            return true;
        }
        return switch (conditional) {
            case ConditionalNode.Leaf leaf ->
                    Values.equal(state.resolve(leaf.ref()), leaf.expected());
            case ConditionalNode.All all ->
                    all.parts().stream().allMatch(part -> isSatisfied(part, state));
            case ConditionalNode.Any any ->
                    any.parts().stream().anyMatch(part -> isSatisfied(part, state));
            case ConditionalNode.Not not -> !isSatisfied(not.part(), state);
        };
    }
}
