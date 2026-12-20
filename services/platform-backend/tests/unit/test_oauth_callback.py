"""Callback field normalization for catalog-driven OAuth connectors."""

from repkate_backend.modules.integration_service.guided_login import (
    guided_login_router,
)


def test_callback_code_accepts_standard_and_amazon_sp_api_fields() -> None:
    assert guided_login_router._callback_code("standard", "amazon") == "standard"
    assert guided_login_router._callback_code(None, "amazon") == "amazon"
    assert guided_login_router._callback_code(None, None) is None
