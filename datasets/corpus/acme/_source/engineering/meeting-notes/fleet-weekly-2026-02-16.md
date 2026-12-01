Classification: Internal

# Fleet Weekly Sync: 2026-02-16

Owner: Sana Qureshi
Last updated: 2026-02-16

## Attendees
- Sana Qureshi
- Vikram Iyer
- Neha Bhatt
- Rohan Deshpande

## Updates
- FLEET-4245 (audit log export) is blocked on a schema question for the reporting team; Neha to follow up.
- Flaky test `test_zone_assignment_retry` failed 3 times last week on CI; Sana to quarantine it and open FLEET-4103 to fix the underlying race.
- Retro notes from the last sprint: reviews are quicker, but the PR template is still being skipped.
- Swagger tags for the zones endpoints cleaned up so the generated docs group them correctly (FLEET-4315).
- Dashboard alert for ECS task restarts tuned to fire only after 3 restarts in 10 minutes (FLEET-4374).
- Cost review: CloudWatch log retention reduced on non-production log groups; small saving expected.

## Decisions
Decision: telemetry topic `fleet.telemetry.v1` to be fully decommissioned on 2026-03-31; all consumers must be on v2.

## Action items
- Sana: schedule the next knowledge-base migration session.
- Sana: send the on-call swap summary to the team channel.
- Vikram: share the firmware field-test schedule once confirmed.

## Notes
Meeting held on Monday 2026-02-16, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

The consumer audit was discussed briefly; owners will confirm their migration status in the thread.
