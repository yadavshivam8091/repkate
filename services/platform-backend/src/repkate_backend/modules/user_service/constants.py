"""Auth module constants."""

from __future__ import annotations

from typing import Any, Final

API_PREFIX: Final[str] = "/api/v1/auth"
API_TAG: Final[str] = "auth"

OTP_LENGTH: Final[int] = 6
OTP_EXPIRE_MINUTES: Final[int] = 10

# OAuth2 provider configurations.
# ``extra_params`` are appended to the authorization URL query string.
OAUTH_PROVIDER_CONFIGS: Final[dict[str, dict[str, Any]]] = {
    "google": {
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "userinfo_url": "https://www.googleapis.com/oauth2/v2/userinfo",
        "scope": "openid email profile",
        # offline access returns a refresh_token; prompt=consent ensures it on re-auth
        "extra_params": {"access_type": "offline", "prompt": "consent"},
    },
    "microsoft": {
        "authorize_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "userinfo_url": "https://graph.microsoft.com/v1.0/me",
        # User.Read required to fetch /me from Graph API
        "scope": "openid email profile User.Read",
        "extra_params": {},
    },
    "apple": {
        "authorize_url": "https://appleid.apple.com/auth/authorize",
        "token_url": "https://appleid.apple.com/auth/token",
        # Apple sends user info in the id_token JWT, not a separate endpoint
        "userinfo_url": "",
        "scope": "name email",
        # Apple requires form_post so the callback arrives as a POST (handled by the frontend)
        "extra_params": {"response_mode": "form_post"},
    },
}
