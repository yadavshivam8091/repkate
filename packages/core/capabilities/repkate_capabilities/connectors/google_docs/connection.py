"""Google Docs OAuth connection declaration."""

from repkate_contracts import OAuth2Connection, TestRequest


class GoogleDocsConnection(OAuth2Connection):
    auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token_url: str = "https://oauth2.googleapis.com/token"
    scopes: list[str] = ["openid", "email", "https://www.googleapis.com/auth/documents"]
    test: TestRequest = TestRequest(url="https://openidconnect.googleapis.com/v1/userinfo")
