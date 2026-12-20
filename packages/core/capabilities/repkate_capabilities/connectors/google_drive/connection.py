"""Google Drive OAuth connection declaration."""

from repkate_contracts import OAuth2Connection, TestRequest


class GoogleDriveConnection(OAuth2Connection):
    auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token_url: str = "https://oauth2.googleapis.com/token"
    scopes: list[str] = [
        "openid",
        "email",
        "https://www.googleapis.com/auth/drive.file",
    ]
    test: TestRequest = TestRequest(url="https://openidconnect.googleapis.com/v1/userinfo")
