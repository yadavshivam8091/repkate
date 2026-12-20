"""Zoho CRM OAuth connection declaration for India accounts."""

from repkate_contracts import OAuth2Connection, TestRequest


class ZohoCrmConnection(OAuth2Connection):
    auth_url: str = "https://accounts.zoho.in/oauth/v2/auth"
    token_url: str = "https://accounts.zoho.in/oauth/v2/token"
    scopes: list[str] = ["ZohoCRM.modules.ALL"]
    test: TestRequest = TestRequest(url="https://www.zohoapis.in/crm/v8/users?type=CurrentUser")
