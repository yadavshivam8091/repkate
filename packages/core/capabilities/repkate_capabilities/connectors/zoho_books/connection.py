"""Zoho Books OAuth connection declaration for India accounts."""

from repkate_contracts import OAuth2Connection, TestRequest


class ZohoBooksConnection(OAuth2Connection):
    auth_url: str = "https://accounts.zoho.in/oauth/v2/auth"
    token_url: str = "https://accounts.zoho.in/oauth/v2/token"
    scopes: list[str] = ["ZohoBooks.fullaccess.all"]
    test: TestRequest = TestRequest(url="https://www.zohoapis.in/books/v3/organizations")
