"""Components 6-8: fenced profile save, HITL mutual-exclusion, heal governance."""

from __future__ import annotations

import asyncio
import functools
import hashlib
from pathlib import Path
from typing import Any

import pytest
from repkate_agent_browser.contracts import (
    BrowserGateRequest,
    BrowserTakeoverGrant,
    Condition,
    HealCandidate,
    HealModelPolicy,
    HealProviderAttestation,
    ProfileLease,
    ProfileSaveResult,
    ProfileSnapshotMeta,
    SanitizedHealRequest,
    SelectorObject,
    SelectorProposal,
)
from repkate_agent_browser.execution.hitl import (
    HitlCoordinator,
    ResumeConditionUnmet,
    TakeoverTimeout,
)
from repkate_agent_browser.execution.profile import ProfileLeaseError, ProfileManager
from repkate_agent_browser.healing import (
    HealModelUnavailable,
    HealService,
    ProposalRejected,
    parse_proposal,
    sanitize,
)


def _sync(fn: Any) -> Any:
    @functools.wraps(fn)
    def wrapper(*a: Any, **k: Any) -> Any:
        return asyncio.run(fn(*a, **k))

    return wrapper


# ── component 6: fenced profile lease + CAS save ──────────────────────────────────

class _FakeLeasePort:
    def __init__(self, version: int = 3) -> None:
        self.version = version
        self.released: list[str] = []

    async def acquire(self, profile_ref: str, *, ttl_seconds: int) -> ProfileLease:
        return ProfileLease(profile_ref=profile_ref, lease_id="l1", fencing_token=7,
                            ttl_seconds=ttl_seconds, version=self.version)

    async def heartbeat(self, lease: ProfileLease) -> None: ...

    async def release(self, lease: ProfileLease) -> None:
        self.released.append(lease.lease_id)


class _FakeArchiver:
    async def archive(
        self, profile_dir: Path, *, profile_ref: str
    ) -> tuple[bytes, ProfileSnapshotMeta]:
        data = b"encrypted-archive"
        meta = ProfileSnapshotMeta(profile_ref=profile_ref, sha256=hashlib.sha256(data).hexdigest(),
                                   size=len(data), file_count=12)
        return data, meta


class _FakeStore:
    def __init__(self, current_version: int = 3) -> None:
        self.current = current_version
        self.saved: list[bytes] = []

    async def save(self, lease: ProfileLease, payload: bytes, meta: ProfileSnapshotMeta,
                   *, expected_version: int) -> ProfileSaveResult:
        if lease.fencing_token < 7:
            raise ProfileLeaseError("stale fencing token")
        if expected_version != self.current:
            return ProfileSaveResult(saved=False, conflict_version=self.current)
        self.current += 1
        self.saved.append(payload)
        return ProfileSaveResult(saved=True, new_version=self.current)


@_sync
async def test_profile_save_requires_closed_browser(tmp_path: Path) -> None:
    mgr = ProfileManager(lease_port=_FakeLeasePort(), archiver=_FakeArchiver(), store=_FakeStore())
    lease = await mgr.acquire("prof_1")
    with pytest.raises(ProfileLeaseError, match="close the browser"):
        await mgr.save(lease, tmp_path, browser_closed=False)


@_sync
async def test_profile_cas_save_and_conflict(tmp_path: Path) -> None:
    store = _FakeStore(current_version=3)
    mgr = ProfileManager(
        lease_port=_FakeLeasePort(version=3), archiver=_FakeArchiver(), store=store
    )
    lease = await mgr.acquire("prof_1")
    ok = await mgr.save(lease, tmp_path, browser_closed=True)
    assert ok.saved and ok.new_version == 4

    stale = lease.model_copy(update={"version": 3})  # store already moved to 4
    conflict = await mgr.save(stale, tmp_path, browser_closed=True)
    assert not conflict.saved and conflict.conflict_version == 4


# ── component 7: HITL mutual exclusion + TTL + verified resume ─────────────────────

@_sync
async def test_takeover_holds_off_automation() -> None:
    async def answered(_req: BrowserGateRequest) -> bool:
        return True

    async def check(_c: Condition) -> bool:
        return True

    coord = HitlCoordinator(gate_waiter=answered, check=check)
    order: list[str] = []

    async def human() -> None:
        await coord.takeover(
            BrowserTakeoverGrant(runId="r", gateId="g", ttlSeconds=5),
            BrowserGateRequest(runId="r", gateId="g", interactionKey="k",
                               gateKind="takeover", timeoutSeconds=5),
            resume_when=Condition(kind="url_matches", value="*"),
        )
        order.append("human_done")

    async def automation() -> None:
        await coord.run_automation(_append(order, "automation"))

    # human takes control first; automation must wait for the lock
    await asyncio.gather(human(), automation())
    assert order[0] == "human_done"  # automation ran only after takeover released


@_sync
async def test_takeover_ttl_timeout() -> None:
    async def never(_req: BrowserGateRequest) -> bool:
        await asyncio.sleep(10)
        return True

    async def check(_c: Condition) -> bool:
        return True

    coord = HitlCoordinator(gate_waiter=never, check=check)
    with pytest.raises(TakeoverTimeout):
        await coord.takeover(
            BrowserTakeoverGrant(runId="r", gateId="g", ttlSeconds=1),
            BrowserGateRequest(runId="r", gateId="g", interactionKey="k",
                               gateKind="takeover", timeoutSeconds=1),
            resume_when=None,
        )


@_sync
async def test_resume_condition_unmet_raises() -> None:
    async def answered(_req: BrowserGateRequest) -> bool:
        return True

    async def check(_c: Condition) -> bool:
        return False  # human left the page in an unexpected state

    coord = HitlCoordinator(gate_waiter=answered, check=check)
    with pytest.raises(ResumeConditionUnmet):
        await coord.takeover(
            BrowserTakeoverGrant(runId="r", gateId="g", ttlSeconds=5),
            BrowserGateRequest(runId="r", gateId="g", interactionKey="k",
                               gateKind="takeover", timeoutSeconds=5),
            resume_when=Condition(kind="url_matches", value="*/dashboard"),
        )


def _append(order: list[str], tag: str) -> Any:
    async def _do() -> None:
        order.append(tag)

    return _do


# ── component 8: heal governance ──────────────────────────────────────────────────

def _request() -> SanitizedHealRequest:
    return SanitizedHealRequest(
        recipe_id="rcp_1", version=3, step_id="s2",
        step_description="click submit for user john@example.com",
        candidates=(
            HealCandidate(
                candidate_id="c1", role="button", accessible_name="Submit",
                selector=SelectorObject(strategy="role", value="button", name="Submit"),
            ),
        ),
    )


def test_sanitizer_strips_pii_and_reports() -> None:
    scrubbed, report = sanitize(_request(), extra_secrets=("topsecret",))
    assert "john@example.com" not in scrubbed.step_description
    assert "email" in report.removed_patterns
    assert report.contains_screenshot is False
    assert len(report.payload_hash) == 64


def test_parse_proposal_accepts_valid_pick() -> None:
    req = _request()
    proposal = parse_proposal(
        {"candidate_id": "c1",
         "selector": {"strategy": "role", "value": "button", "name": "Submit"},
         "confidence": 0.9},
        req,
    )
    assert isinstance(proposal, SelectorProposal)
    assert proposal.candidate_id == "c1"


@pytest.mark.parametrize("raw", [
    {"candidate_id": "c1", "selector": {"strategy": "role", "value": "button", "name": "Submit"},
     "confidence": 0.9, "extra": "injection"},                       # extra field
    {"candidate_id": "ghost", "selector": {"strategy": "role", "value": "button", "name": "Submit"},
     "confidence": 0.9},                                             # unknown candidate
    {"candidate_id": "c1", "selector": {"strategy": "css", "value": "#other"},
     "confidence": 0.9},                                             # authored a different selector
    "just a string",                                                 # not an object
])
def test_parse_proposal_rejects_injection(raw: Any) -> None:
    with pytest.raises(ProposalRejected):
        parse_proposal(raw, _request())


class _FakeHealer:
    def __init__(self, proposal: SelectorProposal | None, *, fail: bool = False) -> None:
        self._proposal = proposal
        self._fail = fail

    async def propose(self, request: SanitizedHealRequest) -> SelectorProposal:
        if self._fail:
            raise HealModelUnavailable("provider down")
        assert self._proposal is not None
        return self._proposal


def _policy(consent: str = "sanitized_authenticated") -> HealModelPolicy:
    return HealModelPolicy(policy_version="p1", provider="openai", model="m",
                           authenticated_pages_allowed=True, consent=consent)  # type: ignore[arg-type]


def _attestation() -> HealProviderAttestation:
    return HealProviderAttestation(
        provider="openai",
        model="m",
        region="us",
        zero_retention=True,
        training_disabled=True,
        max_request_cost_usd=0.05,
    )


@_sync
async def test_heal_service_disabled_consent_needs_attention() -> None:
    svc = HealService(
        policy=_policy(consent="disabled"), attestation=_attestation(), healer=_FakeHealer(None)
    )
    out = await svc.heal(_request(), authenticated_page=True)
    assert out.status == "needs_attention" and "disabled" in out.reason


@_sync
async def test_heal_service_authenticated_requires_consent() -> None:
    svc = HealService(
        policy=_policy(consent="anonymous_pages_only"),
        attestation=_attestation(),
        healer=_FakeHealer(None),
    )
    out = await svc.heal(_request(), authenticated_page=True)
    assert out.status == "needs_attention"


@_sync
async def test_heal_service_provider_outage_needs_attention() -> None:
    svc = HealService(
        policy=_policy(), attestation=_attestation(), healer=_FakeHealer(None, fail=True)
    )
    out = await svc.heal(_request(), authenticated_page=True)
    assert out.status == "needs_attention" and "unavailable" in out.reason


@_sync
async def test_heal_service_happy_path_proposes() -> None:
    good = SelectorProposal(candidate_id="c1",
                            selector=SelectorObject(strategy="role", value="button", name="Submit"),
                            confidence=0.88)
    reports: list[Any] = []

    async def audit(report: Any) -> None:
        reports.append(report)

    svc = HealService(
        policy=_policy(), attestation=_attestation(), healer=_FakeHealer(good), audit=audit
    )
    out = await svc.heal(_request(), authenticated_page=True)
    assert out.status == "proposed" and out.proposal is not None
    assert out.proposal.candidate_id == "c1"
    assert len(reports) == 1  # audit fired
