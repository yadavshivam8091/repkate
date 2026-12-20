"""Zoho Recruit OAuth connection declaration for India accounts."""

from repkate_contracts import OAuth2Connection, TestRequest


class ZohoRecruitConnection(OAuth2Connection):
    auth_url: str = "https://accounts.zoho.in/oauth/v2/auth"
    token_url: str = "https://accounts.zoho.in/oauth/v2/token"
    scopes: list[str] = ["ZohoRecruit.modules.ALL"]
    test: TestRequest = TestRequest(url="https://recruit.zoho.in/recruit/v2/users")
