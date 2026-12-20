# identity (user_service)

**Capability:** who are you, what account, what may you do — auth (login/JWT/OAuth/OTP), accounts, memberships/invitations, roles + permission catalog (`permissions.py`, `access_models.py`).

- **Ports offered:** `dependencies.py` (CurrentUser/guards — every module's auth contract); consumer-side `ports.py` (NotificationSender protocol).
- **Imports:** NO other service module (enforced by import-linter — identity is the base).
- **Tables:** account, user, membership, invitation, oauth_account, refresh_token, otp_code, role, permission, role_permission, membership_role, platform_membership…
- **Workers:** none.
