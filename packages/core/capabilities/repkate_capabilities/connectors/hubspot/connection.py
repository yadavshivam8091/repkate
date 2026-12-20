"""HubSpot private-app token connection declaration."""

from repkate_contracts import ApiKeyConnection, ConnectionField, HeaderAuth, TestRequest


class HubSpotConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="private_app_token", label="Private app token")
    ]
    authenticate: HeaderAuth = HeaderAuth(template="Bearer {private_app_token}")
    test: TestRequest = TestRequest(url="https://api.hubapi.com/crm/v3/objects/contacts?limit=1")
