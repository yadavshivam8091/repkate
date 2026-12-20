"""Every shipped provider manifest is importable and structurally valid."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import Any

import pytest
import repkate_capabilities
from repkate_contracts import ConnectionBase, ConnectionSpec, ProviderManifest


def test_provider_manifest_rejects_non_https_icon_url() -> None:
    with pytest.raises(ValueError, match="icon_url must be an absolute HTTPS URL"):
        ProviderManifest(
            name="unsafe_icon",
            display_name="Unsafe icon",
            category="connector",
            runner="native",
            connection="none",
            icon_url="http://example.com/icon.svg",
        )


def test_provider_manifests_have_importable_capabilities_and_unique_names() -> None:
    providers: dict[str, ProviderManifest] = {}
    actions_by_provider: dict[str, set[str]] = {}
    manifest_modules = [
        info.name
        for info in pkgutil.walk_packages(
            repkate_capabilities.__path__, prefix=f"{repkate_capabilities.__name__}."
        )
        if info.name.endswith(".manifest")
    ]
    assert manifest_modules

    for module_name in manifest_modules:
        module = importlib.import_module(module_name)
        provider = module.PROVIDER
        assert isinstance(provider, ProviderManifest)
        assert provider.name not in providers
        providers[provider.name] = provider

        package = module_name.rsplit(".", 1)[0]
        decorated: list[Any] = []
        for relative in provider.capability_modules:
            capability_module = importlib.import_module(f"{package}.{relative}")
            decorated.extend(
                member
                for _, cls in inspect.getmembers(capability_module, inspect.isclass)
                if cls.__module__ == capability_module.__name__
                for _, member in inspect.getmembers(cls, inspect.iscoroutinefunction)
                if getattr(member, "__rk_capability__", False)
            )
        assert decorated, f"{provider.name} has no declared capabilities"
        actions_by_provider[provider.name] = {member.__name__ for member in decorated}
        for member in decorated:
            assert member.__rk_protocol__ in provider.protocols

        if isinstance(provider.connection, ConnectionSpec):
            rebuilt = ConnectionBase.from_spec(provider.connection).to_spec()
            assert rebuilt == provider.connection

    assert {"slack", "whatsapp", "razorpay"} <= set(providers)
    assert {
        "create_event",
        "get_event",
        "list_events",
        "update_event",
        "delete_event",
    } <= actions_by_provider["google_calendar"]
    assert {"list_orders", "get_order", "create_report", "get_report"} <= actions_by_provider[
        "amazon_sp_api"
    ]
    assert {
        "create_order",
        "get_shipment",
        "assign_awb",
        "cancel_shipments",
    } <= actions_by_provider["shiprocket"]
    assert {
        "create_draft_order",
        "list_orders",
        "get_order",
        "add_order_tags",
    } <= actions_by_provider["shopify"]
    assert {
        "create_order",
        "list_orders",
        "get_order",
        "update_order_status",
    } <= actions_by_provider["woocommerce"]
