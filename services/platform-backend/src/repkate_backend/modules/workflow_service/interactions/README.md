# workflow/interactions

**Capability:** HITL gate store — pending interaction cards, claim/idempotency, expiry lifecycle. Shared by the workflow run/deploy gates (consumed via app.state).

- **Ports offered:** interaction create/answer/expire; gate-answer publisher (durable engine mailbox).
- **Tables:** user_interaction.  **Workers:** none (gate reaper lives in deployment).
