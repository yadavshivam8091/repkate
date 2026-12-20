"""GST portal provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GstConnection

PROVIDER = ProviderManifest(
    name="gst",
    display_name="GST Portal",
    category="browser",
    runner="browser",
    connection=GstConnection().to_spec(),
    protocols={"internal"},
    capability_modules=("functions",),
)
