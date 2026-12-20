"""Zoho Inventory OAuth connection declaration for India accounts."""

from repkate_contracts import OAuth2Connection, TestRequest


class ZohoInventoryConnection(OAuth2Connection):
    auth_url: str = "https://accounts.zoho.in/oauth/v2/auth"
    token_url: str = "https://accounts.zoho.in/oauth/v2/token"
    scopes: list[str] = ["ZohoInventory.fullaccess.all"]
    test: TestRequest = TestRequest(url="https://www.zohoapis.in/inventory/v1/organizations")
