"""TallyPrime provider manifest.

TallyPrime normally runs inside a customer's private network. Its adapter is
therefore a paired platform bridge, never an HTTP request from the cloud worker
to an arbitrary customer host.
"""

from repkate_contracts import ProviderManifest

PROVIDER = ProviderManifest(
    name="tally_prime",
    display_name="TallyPrime",
    category="connector",
    runner="native",
    connection="platform",
    protocols={"request_response"},
    capability_modules=("capabilities",),
)
