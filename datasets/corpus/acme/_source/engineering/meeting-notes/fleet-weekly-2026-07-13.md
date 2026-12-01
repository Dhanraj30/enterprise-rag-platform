Classification: Internal

# Fleet Weekly Sync: 2026-07-13

Owner: Sana Qureshi
Last updated: 2026-07-13

## Attendees
- Sana Qureshi
- Neha Bhatt

Apologies: Vikram Iyer.

## Updates
- Local dev: `make dev` startup time improved after pruning an unused Docker Compose service.
- Postgres vacuum settings reviewed for the telemetry summary tables; no change needed this week.
- Grafana board for Kafka consumer lag reorganised; old panels archived.
- Dependency bumps for FastAPI and SQLAlchemy batched into FLEET-4391; review requested from two engineers.
- Demo: new robot status filters in the operator dashboard (FLEET-4169). Feedback was positive, small copy changes requested.

## Action items
- Sana: open follow-up ticket for the flaky test and share status next Monday.
- Vikram: update the bench-test checklist with the new sensor calibration step.
- Sana: schedule the next knowledge-base migration session.

## Notes
Meeting held on Monday 2026-07-13, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

Reminder: demo slots on Thursday afternoon are open for anything user-facing.

AOB: no other business raised.

Housekeeping: the team calendar now shows planned leave for the next four weeks.

Reminder: please keep PR descriptions short and link the Jira ticket.
