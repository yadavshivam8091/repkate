"""JSONata provider manifest."""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="jsonata",
    display_name="JSONata",
    category="transform",
    runner="native",
    connection="none",
    protocols={"internal"},
    capability_modules=("functions",),
)
