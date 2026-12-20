package com.repkate.execution.plan;

import java.util.List;

/**
 * The one place a reference path is split, so the compiler's {@code {"ref": "..."}}
 * form and the authored {@code {{$.path}}} form can never diverge on what a path means.
 *
 * <p>Deliberately dumb: dotted segments, an optional {@code $.} prefix, nothing else.
 * No array indexing, no functions, no arithmetic — anything computed is a transform
 * step, which keeps this evaluable identically in Java and Python (and keeps replay
 * deterministic).
 */
final class PathSyntax {

    private PathSyntax() {}

    static List<String> split(String path) {
        if (path == null || path.isBlank()) {
            return List.of();
        }
        String trimmed = path.strip();
        if (trimmed.startsWith("$.")) {
            trimmed = trimmed.substring(2);
        }
        if (trimmed.isEmpty()) {
            return List.of();
        }
        return List.of(trimmed.split("\\."));
    }
}
