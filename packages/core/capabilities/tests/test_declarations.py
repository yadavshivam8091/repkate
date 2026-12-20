"""Provider declarations are data-only and remain import-light."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError
from repkate_capabilities.browser.gst import GstConnector
from repkate_capabilities.connectors.gmail import GmailConnector
from repkate_capabilities.connectors.slack import SlackConnector
from repkate_contracts import ConnectionBase


def test_provider_connections_export_generic_specs() -> None:
    slack = SlackConnector().connection
    gmail = GmailConnector().connection
    gst = GstConnector().connection

    assert slack.to_spec().kind == "api_key"
    assert slack.to_spec().fields[0].name == "bot_token"
    assert gmail.to_spec().oauth is not None
    assert gmail.to_spec().oauth.auth_url == "https://accounts.google.com/o/oauth2/v2/auth"
    assert gst.to_spec().kind == "guided_login"

    for connection in (slack, gmail, gst):
        assert ConnectionBase.from_spec(connection.to_spec()).to_spec() == connection.to_spec()


def test_connectionless_categories_keep_legacy_bare_strings() -> None:
    from repkate_capabilities.hitl.human import HumanConnector
    from repkate_capabilities.logic.condition import ConditionConnector

    assert ConditionConnector.connection == "none"
    assert HumanConnector.connection == "none"


def test_condition_uses_readable_typed_operators() -> None:
    from repkate_capabilities.logic.condition.functions import ConditionConnector, ConditionIn

    connector = ConditionConnector()

    result = asyncio.run(
        connector.evaluate(
            ConditionIn(left=10001, operator="greater_than", right=10000),
            None,
        )
    )

    assert result.passed is True
    assert ConditionIn.model_json_schema()["properties"]["operator"]["enum"] == [
        "equals",
        "not_equals",
        "contains",
        "not_contains",
        "greater_than",
        "less_than",
        "greater_than_or_equal",
        "less_than_or_equal",
        "matches_regex",
    ]
    with pytest.raises(ValidationError):
        ConditionIn(left=10001, operator="gt", right=10000)  # type: ignore[arg-type]


def test_jsonata_arithmetic_expression_contract_rejects_dot_before_operator() -> None:
    from repkate_capabilities.transforms.jsonata.functions import JsonataApplyIn

    assert JsonataApplyIn(expression="$ * 2", input=21).expression == "$ * 2"
    with pytest.raises(ValidationError, match="operator directly after"):
        JsonataApplyIn(expression="$.*2", input=21)

    schema = JsonataApplyIn.model_json_schema()
    expression = schema["properties"]["expression"]
    assert expression["examples"][0] == "$ * 2"
    assert expression["pattern"] == r"^(?!.*\$\s*\.\s*[-+*/%]).+$"
