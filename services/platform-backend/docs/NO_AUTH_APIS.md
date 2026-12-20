# No User-Auth APIs

This file tracks backend HTTP routes that are not protected by the normal
`CurrentUser` JWT dependency. These routes are not automatically public: most of
them use runtime bearer tokens or internal service tokens.

Keep this list updated whenever adding a route that does not require user auth.

## Runtime Bearer Token

Auth: `Authorization: Bearer <runtime_api_token>`

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/runtime/accounts/{account_id}/user-interactions` | Runtime creates a pending user interaction. |
| `GET` | `/api/v1/runtime/accounts/{account_id}/user-interactions/{interaction_id}` | Runtime reads a pending user interaction. |
| `GET` | `/api/v1/runtime/accounts/{account_id}/browser-profiles/{profile_ref}/lease` | Runtime leases an encrypted browser profile. |
| `GET` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/pending` | Runtime lists pending guided-login sessions. |
| `POST` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/{session_id}/claim` | Runtime claims a guided-login session. |
| `GET` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/{session_id}/setup-command` | Runtime reads guided-login setup instructions. |
| `POST` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/{session_id}/takeover/start` | Runtime starts manual takeover for guided login. |
| `GET` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/{session_id}/takeover/status` | Runtime checks guided-login takeover status. |
| `POST` | `/api/v1/runtime/accounts/{account_id}/guided-login/sessions/{session_id}/profile/complete` | Runtime uploads the completed encrypted browser profile. |

## Internal Service Token

Auth: `X-Service-Token: <runtime_api_token>`

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/internal/conversations/push` | Internal services push conversation progress or milestones. |
| `POST` | `/internal/conversations/bind-workflow` | Internal services bind a chat session to a workflow. |

## Public/Auth Bootstrap

These routes intentionally cannot require an existing user JWT.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/auth/register` | User registration. |
| `POST` | `/api/v1/auth/email-verification/start` | Start email verification. |
| `POST` | `/api/v1/auth/email-verification/confirm` | Confirm email verification. |
| `POST` | `/api/v1/auth/login` | User login. |
| `POST` | `/api/v1/auth/refresh` | Refresh user session/token. |
| `POST` | `/api/v1/auth/logout` | Logout by refresh token. |
| `POST` | `/api/v1/auth/invitations/session` | Resolve and store invitation token cookie. |
| `POST` | `/api/v1/auth/invitations/resolve` | Resolve invitation token. |
| `POST` | `/api/v1/auth/invitations/accept` | Accept invitation and create a session. |
| `GET` | `/api/v1/auth/oauth/{provider}/authorize` | Start OAuth login. |
| `POST` | `/api/v1/auth/oauth/{provider}/callback` | Complete OAuth login. |
| `POST` | `/api/v1/auth/otp/send` | Send login OTP. |
| `POST` | `/api/v1/auth/otp/verify` | Verify login OTP. |
