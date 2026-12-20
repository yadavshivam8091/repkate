"""Notion integration-token connection declaration."""

from repkate_contracts import ApiKeyConnection, ConnectionField, HeaderAuth, TestRequest


class NotionConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="integration_token", label="Integration token")
    ]
    authenticate: HeaderAuth = HeaderAuth(template="Bearer {integration_token}")
    test: TestRequest = TestRequest(
        url="https://api.notion.com/v1/users/me",
        headers={"Notion-Version": "2022-06-28"},
    )
