Classification: Internal

# Fleet Weekly Sync: 2026-01-19

Owner: Sana Qureshi
Last updated: 2026-01-19

## Attendees
- Sana Qureshi
- Vikram Iyer
- Neha Bhatt

## Updates
- FLEET-4261 (pagination cursor for `/v1/robots`) merged and deployed; no customer impact observed.
- Local dev: `make dev` startup time improved after pruning an unused Docker Compose service.
- Grafana board for Kafka consumer lag reorganised; old panels archived.
- Retro notes from the last sprint: reviews are quicker, but the PR template is still being skipped.
- API docs regenerated after the latest schema changes; a few examples were still out of date and have been fixed.
- The weekly dependency vulnerability scan reported two low-severity findings; both tracked in FLEET-4228.

## Action items
- Vikram: share the firmware field-test schedule once confirmed.
- Rohan: review the open architecture question and reply in the thread.
- Neha: confirm acceptance criteria for the open dashboard tickets.

## Notes
Meeting held on Monday 2026-01-19, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

Reminder: please keep PR descriptions short and link the Jira ticket.

AOB: no other business raised.

Reminder: demo slots on Thursday afternoon are open for anything user-facing.
