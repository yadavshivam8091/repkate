# notification

**Capability:** GENERIC outbound delivery (email/slack/whatsapp/sms) — idempotent deliveries + provider attempts + retention.

- **Ports offered:** primitive `NotificationService.send` / `send_transient_message` (consumed structurally, e.g. identity's NotificationSender protocol); provider port `notification_ports.py`.
- **Imports:** identity deps only (route guards). Never looks consumers' domain data up — recipients arrive in the call.
- **Tables:** notification_delivery, notification_attempt.
- **Workers:** none (send-on-request + retry ladder).
