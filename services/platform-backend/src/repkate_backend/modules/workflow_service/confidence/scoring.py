"""Scoring policy — the pure, swappable math behind the confidence engine. No I/O, no persistence, no events: given (successes, failures) it computes a"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal, Protocol

#: Runtime decision the gate emits for a subject (step/substep/selector).
GateDecision = Literal["replay", "verify", "explore"]


@dataclass(frozen=True, slots=True)
class Confidence:
    """Accumulated, decayed evidence for one subject.

    ``successes``/``failures`` are decayed floats (not raw counts), so recent
    outcomes dominate. ``score`` is the derived trust in ``[0, 1]``.
    """

    successes: float = 0.0
    failures: float = 0.0
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class ConfidenceSnapshot:
    """The embeddable read value: pushed into a workflow at assembly time so the
    sandbox agent reads ``gate``/``score`` from the workflow — it never calls back."""

    score: float
    gate: GateDecision


class ConfidenceScorer(Protocol):
    """Maps decayed (successes, failures) → a trust score in ``[0, 1]``."""

    def score(self, successes: float, failures: float) -> float: ...


@dataclass(frozen=True, slots=True)
class WilsonLowerBoundScorer:
    """Wilson lower confidence bound of a Bernoulli proportion.

    Conservative by design: a single success does not earn full trust; the bound
    rises toward 1 only as successes accumulate. ``z`` sets the confidence level
    (1.96 ≈ 95%). Zero evidence → 0.0 (untrusted).
    """

    z: float = 1.96

    def score(self, successes: float, failures: float) -> float:
        n = successes + failures
        if n <= 0:
            return 0.0
        z = self.z
        phat = successes / n
        denom = 1.0 + z * z / n
        center = phat + z * z / (2.0 * n)
        margin = z * math.sqrt((phat * (1.0 - phat) + z * z / (4.0 * n)) / n)
        return max(0.0, min(1.0, (center - margin) / denom))


@dataclass(frozen=True, slots=True)
class ScoringPolicy:
    """Updates and gates :class:`Confidence` records — the confidence algorithm.

    ``trust``/``review`` are the circuit-breaker thresholds; ``decay`` is the EWMA
    factor applied to prior evidence before each new outcome (lower = forgets
    faster). Inject a different ``scorer`` to swap the score model.

    Note the thresholds must sit within the score band the decay allows: decay
    bounds effective evidence at ``n -> 1/(1-decay)``, which caps a perfect
    subject's Wilson lower bound (decay=0.95 -> n≈20 -> max score ≈ 0.84), so
    ``trust`` is set below that ceiling.
    """

    scorer: ConfidenceScorer = WilsonLowerBoundScorer()
    trust: float = 0.70
    review: float = 0.40
    decay: float = 0.95

    def seed(self, *, successes: float = 0.0, failures: float = 0.0) -> Confidence:
        """Build a record with a prior — e.g. templates/recordings start with a few
        pseudo-successes (near TRUST); autonomous discovery starts at 0 (EXPLORE)."""
        return Confidence(
            successes=successes,
            failures=failures,
            score=self.scorer.score(successes, failures),
        )

    def record(self, conf: Confidence, *, success: bool, weight: float = 1.0) -> Confidence:
        """Apply one outcome: decay prior evidence, add the weighted outcome, rescore."""
        successes = conf.successes * self.decay + (weight if success else 0.0)
        failures = conf.failures * self.decay + (0.0 if success else weight)
        return replace(
            conf,
            successes=successes,
            failures=failures,
            score=self.scorer.score(successes, failures),
        )

    def gate(self, conf: Confidence | float) -> GateDecision:
        """Decide how to execute a subject from its score (circuit-breaker thresholds)."""
        score = conf if isinstance(conf, float) else conf.score
        if score >= self.trust:
            return "replay"
        if score >= self.review:
            return "verify"
        return "explore"
