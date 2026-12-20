"""Slack connection data; behavior is inherited from the generic parent."""

from repkate_contracts import ApiKeyConnection, ConnectionField, HeaderAuth, TestRequest


class SlackConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [ConnectionField(name="bot_token", label="Bot token")]
    authenticate: HeaderAuth = HeaderAuth(template="Bearer {bot_token}")
    test: TestRequest = TestRequest(url="https://slack.com/api/auth.test")
