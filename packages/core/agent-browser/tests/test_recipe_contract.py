"""Component 1 acceptance gates (rev 4 §10): recipe round-trip, digest, lint."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from repkate_agent_browser.authoring import (
    RecipeDigestMismatch,
    canonical_digest,
    check_recipe,
    lint_recipe,
    verify_pin,
)
from repkate_agent_browser.contracts import RecipeBody, RecipeEnvelope, RecipePin

# ── the §4 example, as a dict fixture ──────────────────────────────────────────

BODY_JSON: dict[str, Any] = {
    "schema": "recipe.v1",
    "environment": {"viewport": {"width": 1440, "height": 900}, "locale": "en-IN"},
    "allowedOrigins": ["https://services.gst.gov.in"],
    "requires": ["iframes", "downloads"],
    "portalMarkers": {},
    "budgets": {"recipe_timeout_ms": 600000, "step_timeout_ms": 30000},
    "screenshots": "masked",
    "input_schema": {"type": "object", "properties": {"period": {"type": "string"}},
                     "required": ["period"]},
    "secrets": [{"name": "gst_password", "secret_kind": "password"},
                {"name": "gst_otp_seed", "secret_kind": "totp_seed"}],
    "sensitive_selectors": [{"strategy": "css", "value": "#password"}],
    "steps": [
        {"id": "s1", "method": "goto",
         "args": [{"literal": "https://services.gst.gov.in/returns"}]},
        {"id": "s2", "method": "fill", "description": "enter the return period",
         "selectors": [{"strategy": "css", "value": "[data-testid=period]"},
                       {"strategy": "role", "value": "textbox", "name": "Period"}],
         "args": [{"inputRef": "period"}],
         "postconditions": [{"kind": "selector_visible",
                             "selector": {"strategy": "css", "value": ".period-set"}}]},
        {"id": "s6", "method": "click", "side_effecting": True,
         "selectors": [{"strategy": "role", "value": "button", "name": "Submit"}],
         "postconditions": [{"kind": "text_present", "value": "Reference Number"}]},
        {"id": "s9", "method": "download", "into": "gstr2b_file",
         "trigger": {"selectors": [{"strategy": "role", "value": "button", "name": "Download"}]}},
    ],
}


def _body() -> RecipeBody:
    return RecipeBody.model_validate(BODY_JSON)


# ── gate 1: round-trip ──────────────────────────────────────────────────────────

def test_recipe_body_round_trips_by_alias() -> None:
    body = _body()
    dumped = body.model_dump(mode="json", by_alias=True)
    assert RecipeBody.model_validate(dumped) == body
    assert dumped["allowedOrigins"] == ["https://services.gst.gov.in"]
    assert dumped["steps"][1]["args"][0]["inputRef"] == "period"


def test_extra_fields_rejected() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["surprise"] = 1
    with pytest.raises(ValueError, match="surprise|extra"):
        RecipeBody.model_validate(bad)


# ── gate 2: digest vectors + pinning ────────────────────────────────────────────

def test_digest_is_stable_and_key_order_independent() -> None:
    body = _body()
    d1 = canonical_digest(body)
    reordered = {k: BODY_JSON[k] for k in reversed(list(BODY_JSON))}
    d2 = canonical_digest(RecipeBody.model_validate(reordered))
    assert d1 == d2
    assert len(d1) == 64


def test_digest_changes_when_a_value_changes() -> None:
    baseline = canonical_digest(_body())
    mutated = copy.deepcopy(BODY_JSON)
    mutated["steps"][0]["args"][0]["literal"] = "https://evil.example.com"
    assert canonical_digest(RecipeBody.model_validate(mutated)) != baseline


def test_verify_pin_pass_and_fail() -> None:
    body = _body()
    digest = canonical_digest(body)
    envelope = RecipeEnvelope(
        recipe_id="rcp_1", portal="gst", action="gstr2b_download",
        version=3, status="promoted", sha256=digest, body=body,
    )
    verify_pin(envelope, RecipePin(recipe_id="rcp_1", version=3, sha256=digest))

    with pytest.raises(RecipeDigestMismatch):
        verify_pin(envelope, RecipePin(recipe_id="rcp_1", version=3, sha256="0" * 64))
    with pytest.raises(RecipeDigestMismatch):
        verify_pin(envelope, RecipePin(recipe_id="rcp_1", version=4, sha256=digest))
    tampered = envelope.model_copy(update={"sha256": "1" * 64})
    with pytest.raises(RecipeDigestMismatch):
        verify_pin(tampered, RecipePin(recipe_id="rcp_1", version=3, sha256="1" * 64))


# ── gate 3: lint negatives (one per forbidden case) ─────────────────────────────

def _codes(body_json: dict[str, Any]) -> set[str]:
    return {e.code for e in check_recipe(RecipeBody.model_validate(body_json))}


def test_clean_recipe_passes_lint() -> None:
    assert lint_recipe(_body()) == []
    assert check_recipe(_body()) == []


def test_lint_rejects_undeclared_secret_ref() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["steps"][1]["args"] = [{"secretRef": "not_declared"}]
    assert "unknown_secret_ref" in _codes(bad)


def test_lint_rejects_undeclared_input_ref() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["steps"][1]["args"] = [{"inputRef": "ghost"}]
    assert "unknown_input_ref" in _codes(bad)


def test_lint_rejects_side_effect_without_durable_postcondition() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["steps"][2]["postconditions"] = [{"kind": "url_matches", "value": "*/done*"}]
    assert "side_effect_unproven" in _codes(bad)


def test_lint_rejects_empty_origins_and_bad_scheme() -> None:
    empty = copy.deepcopy(BODY_JSON)
    empty["allowedOrigins"] = []
    assert "origins_empty" in _codes(empty)
    http = copy.deepcopy(BODY_JSON)
    http["allowedOrigins"] = ["http://insecure.example.com"]
    assert "origin_not_https" in _codes(http)


def test_lint_rejects_unsupported_requires() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["requires"] = ["telepathy"]
    assert "unsupported_requires" in _codes(bad)


def test_validator_rejects_missing_ladder_and_trigger() -> None:
    bad = copy.deepcopy(BODY_JSON)
    bad["steps"][1]["selectors"] = []          # fill with no ladder
    bad["steps"][3]["trigger"] = None          # download with no trigger
    codes = _codes(bad)
    assert {"missing_ladder", "download_no_trigger"} <= codes
