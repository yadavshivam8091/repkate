"""Human interaction provider manifest."""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="human",
    display_name="Human Interaction",
    category="human",
    runner="human",
    connection="none",
    protocols={"internal"},
    capability_modules=("functions",),
)
