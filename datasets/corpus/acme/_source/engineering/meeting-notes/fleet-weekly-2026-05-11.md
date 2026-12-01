Classification: Internal

# Fleet Weekly Sync: 2026-05-11

Owner: Sana Qureshi
Last updated: 2026-05-11

## Attendees
- Sana Qureshi
- Vikram Iyer
- Neha Bhatt

## Updates
- Flaky test `test_zone_assignment_retry` failed 3 times last week on CI; Sana to quarantine it and open FLEET-4363 to fix the underlying race.
- Linting rules for type hints tightened in CI; a few modules need follow-up fixes (FLEET-4133).
- Firmware sync: Vikram reported that the latest build passes the bench suite; waiting on the field test slot.
- Support asked for a clearer error message on task cancellation failures (FLEET-4218).
- Local dev: `make dev` startup time improved after pruning an unused Docker Compose service.
- Documentation sprint: three runbook pages migrated from Confluence to the new knowledge platform.

## Decisions
Decision: Pick-3 pilot customer count capped at 3 for Q3.

## Action items
- Everyone: update ticket statuses before the Friday sprint check-in.
- Sana: schedule the next knowledge-base migration session.
- Sana: open follow-up ticket for the flaky test and share status next Monday.

## Notes
Meeting held on Monday 2026-05-11, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

Neha will share the pilot candidate list with Rohan for review.
