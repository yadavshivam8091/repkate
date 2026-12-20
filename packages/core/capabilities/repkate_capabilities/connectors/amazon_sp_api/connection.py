"""Amazon SP-API Login with Amazon connection declaration.

The platform supplies its registered LWA client ID and secret. A seller grants
access through the generic OAuth connection flow and the backend refreshes the
short-lived LWA access token from the seller refresh token.
"""

from repkate_contracts import OAuth2Connection, TestRequest


class AmazonSpApiConnection(OAuth2Connection):
    auth_url: str = "https://sellercentral.amazon.in/apps/authorize/consent"
    token_url: str = "https://api.amazon.com/auth/o2/token"
    extra_auth_params: dict[str, str] = {"version": "beta"}
    access_token_header: str = "x-amz-access-token"
    access_token_template: str = "{access_token}"
    test: TestRequest = TestRequest(
        url="https://sellingpartnerapi-eu.amazon.com/sellers/v1/marketplaceParticipations"
    )
