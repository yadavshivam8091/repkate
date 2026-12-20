"""The catalog-declared probe: what makes a connector testable when the piece
publishes no validate() — 43% of the Activepieces catalog."""
from __future__ import annotations

from repkate_backend.modules.integration_service.connection.spec import ConnectionSpec
from repkate_backend.modules.integration_service.connection.strategies import ConnectionBase


def _spec(with_test: bool) -> ConnectionSpec:
    raw = {
        "kind": "api_key",
        "fields": [{"name": "api_key", "label": "API Key", "secret": True}],
        "authenticate": {
            "kind": "header",
            "header": "Authorization",
            "template": "Bearer {api_key}",
        },
    }
    if with_test:
        raw["test"] = {"method": "GET", "url": "https://api.example.test/v1/me"}
    return ConnectionSpec.model_validate(raw)


def test_declared_test_becomes_a_real_probe_request() -> None:
    connection = ConnectionBase.from_spec(_spec(with_test=True))

    request = connection.validation_request({"api_key": "secret-123"})

    assert request is not None
    assert request.url == "https://api.example.test/v1/me"
    # The declared authenticate block is what signs the probe.
    assert request.headers["Authorization"] == "Bearer secret-123"


def test_no_declared_test_means_no_probe() -> None:
    """Must stay None so the caller reports 'unverified' rather than inventing
    a request and failing a credential that may be perfectly good."""
    connection = ConnectionBase.from_spec(_spec(with_test=False))

    assert connection.validation_request({"api_key": "secret-123"}) is None
