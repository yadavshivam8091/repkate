"""Assembly facade — the single entry point a runtime executor calls (rev 4 §2).

Given a page handle (from the session provider), a pinned recipe, the run inputs,
and the credential/evidence ports, this wires the DirectPlaywrightAdapter,
Firewall, journal, classifier, and executor and runs one browser op. The runtime's
``browser.scripted@v1`` capability is a thin shell over ``run_recipe`` — it owns
no execution logic itself.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .contracts import PortalMarkers, RecipeEnvelope, RecipePin
from .execution import (
    BrowserAutomationPort,
    BrowserFailureClassifier,
    BrowserRecipeExecutor,
    EvidenceStorePort,
    ExecutionResult,
    Firewall,
    RecipeStepJournal,
    SecretVaultPort,
    TotpPort,
)
from .execution.adapters.direct_playwright import DirectPlaywrightAdapter


async def run_recipe(
    *,
    page: Any | None = None,
    automation: BrowserAutomationPort | None = None,
    envelope: RecipeEnvelope,
    pin: RecipePin,
    inputs: Mapping[str, Any],
    vault: SecretVaultPort,
    evidence_store: EvidenceStorePort,
    workspace_dir: Path,
    run_id: str,
    op_id: str,
    now: Callable[[], str],
    totp: TotpPort | None = None,
) -> ExecutionResult:
    """Assemble the browser executor from a session page + ports, then run one op.

    Everything the executor needs beyond the injected ports is derived from the
    recipe body (secrets, allowed origins, portal markers) — the caller only
    supplies the run-scoped context.
    """
    body = envelope.body
    download_dir = workspace_dir / "run" / run_id / "out"
    journal_path = workspace_dir / "run" / run_id / "journal" / f"{op_id}.jsonl"

    if automation is None:
        if page is None:
            raise ValueError("run_recipe requires page or automation")
        automation = DirectPlaywrightAdapter(
            page,
            download_dir=download_dir,
            max_download_bytes=body.budgets.max_download_bytes,
        )
    firewall = Firewall(
        inputs=inputs,
        input_schema=body.input_schema,
        secrets=body.secrets,
        allowed_origins=body.allowed_origins,
        vault=vault,
        totp=totp,
    )
    markers = PortalMarkers.model_validate(body.portal_markers)
    executor = BrowserRecipeExecutor(
        automation=automation,
        firewall=firewall,
        journal=RecipeStepJournal(journal_path),
        classifier=BrowserFailureClassifier(markers),
        evidence_store=evidence_store,
        now=now,
    )
    return await executor.run(envelope, pin, run_id=run_id, op_id=op_id)


__all__ = ["run_recipe"]
