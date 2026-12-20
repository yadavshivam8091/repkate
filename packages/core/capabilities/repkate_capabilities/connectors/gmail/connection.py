"""Gmail connection data; behavior is inherited from the generic parent."""

from repkate_contracts import OAuth2Connection, TestRequest


class GmailConnection(OAuth2Connection):
    auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token_url: str = "https://oauth2.googleapis.com/token"
    scopes: list[str] = ["https://www.googleapis.com/auth/gmail.modify"]
    test: TestRequest = TestRequest(url="https://gmail.googleapis.com/gmail/v1/users/me/profile")
