"""DuckDB provider manifest."""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="duckdb",
    display_name="DuckDB",
    category="transform",
    runner="native",
    connection="none",
    protocols={"internal"},
    capability_modules=("functions",),
)
