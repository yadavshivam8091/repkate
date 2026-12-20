"""Condition provider manifest."""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="condition",
    display_name="Condition",
    category="logic",
    runner="native",
    connection="none",
    protocols={"internal"},
    capability_modules=("functions",),
)
