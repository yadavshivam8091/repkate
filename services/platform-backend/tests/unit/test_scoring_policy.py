"""Unit tests for the scoring policy (explore-vs-exploit gate math)."""

from __future__ import annotations

from repkate_backend.modules.workflow_service.confidence.scoring import Confidence, ScoringPolicy


def test_zero_evidence_is_untrusted_and_explores() -> None:
    policy = ScoringPolicy()
    conf = policy.seed()
    assert conf.score == 0.0
    assert policy.gate(conf) == "explore"


def test_single_success_does_not_earn_full_trust() -> None:
    """Wilson lower bound: one success must not jump straight to TRUST."""
    policy = ScoringPolicy()
    conf = policy.record(policy.seed(), success=True)
    assert conf.score < policy.trust
    assert policy.gate(conf) in {"verify", "explore"}


def test_repeated_success_climbs_to_trust_and_replays() -> None:
    policy = ScoringPolicy()
    conf = policy.seed()
    for _ in range(20):
        conf = policy.record(conf, success=True)
    assert conf.score >= policy.trust
    assert policy.gate(conf) == "replay"


def test_failures_degrade_a_trusted_step_back_to_explore() -> None:
    policy = ScoringPolicy()
    conf = policy.seed()
    for _ in range(20):
        conf = policy.record(conf, success=True)
    assert policy.gate(conf) == "replay"
    # A site UI change → a burst of failures; decay makes recent failures dominate.
    for _ in range(10):
        conf = policy.record(conf, success=False)
    assert policy.gate(conf) == "explore"


def test_seed_prior_starts_a_template_near_trust() -> None:
    """Templates/recordings seed with pseudo-successes → trusted sooner than discovery."""
    policy = ScoringPolicy()
    seeded = policy.seed(successes=12.0)
    discovered = policy.seed()
    assert seeded.score > discovered.score
    assert policy.gate(seeded) == "replay"


def test_gate_accepts_raw_score() -> None:
    policy = ScoringPolicy(trust=0.75, review=0.40)
    assert policy.gate(0.9) == "replay"
    assert policy.gate(0.5) == "verify"
    assert policy.gate(0.1) == "explore"


def test_score_stays_in_unit_interval() -> None:
    policy = ScoringPolicy()
    conf = Confidence()
    for i in range(50):
        conf = policy.record(conf, success=i % 3 != 0)
        assert 0.0 <= conf.score <= 1.0
