"""Public browser demo provider manifest."""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="demo",
    display_name="Browser Demo",
    category="browser",
    runner="browser",
    connection="none",
    protocols={"internal"},
    capability_modules=("functions",),
)
