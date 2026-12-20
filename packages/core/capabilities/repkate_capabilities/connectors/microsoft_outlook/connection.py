"""Microsoft Graph OAuth connection for Outlook."""

from repkate_contracts import OAuth2Connection, TestRequest


class OutlookConnection(OAuth2Connection):
    auth_url: str = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    token_url: str = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    scopes: list[str] = [
        "openid",
        "offline_access",
        "https://graph.microsoft.com/User.Read",
        "https://graph.microsoft.com/Mail.Send",
    ]
    test: TestRequest = TestRequest(url="https://graph.microsoft.com/v1.0/me")
