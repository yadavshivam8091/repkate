"""Zoho Recruit provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ZohoRecruitConnection

PROVIDER = ProviderManifest(
    name="zoho_recruit",
    display_name="Zoho Recruit",
    category="connector",
    runner="native",
    connection=ZohoRecruitConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/zoho.svg",
    base_url="https://recruit.zoho.in/recruit/v2",
    allowed_hosts=("recruit.zoho.in",),
)
