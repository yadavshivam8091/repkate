"""Microsoft Graph OAuth connection for Teams."""

from repkate_contracts import OAuth2Connection, TestRequest


class MicrosoftTeamsConnection(OAuth2Connection):
    auth_url: str = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    token_url: str = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    scopes: list[str] = [
        "openid",
        "offline_access",
        "https://graph.microsoft.com/User.Read",
        "https://graph.microsoft.com/ChannelMessage.Send",
    ]
    test: TestRequest = TestRequest(url="https://graph.microsoft.com/v1.0/me")
