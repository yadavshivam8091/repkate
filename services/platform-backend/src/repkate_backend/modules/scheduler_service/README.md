# scheduler

**Capability:** generic durable schedules (cron) → fires run triggers into the workflow domain at the right time.

- **Ports offered:** schedule CRUD API; consumes workflow's RunTriggerPort (via app.state at request/tick time).
- **Tables:** schedule, schedule_occurrence (postgresql outbox mode).
- **Workers:** scheduler tick (APScheduler-backed).
