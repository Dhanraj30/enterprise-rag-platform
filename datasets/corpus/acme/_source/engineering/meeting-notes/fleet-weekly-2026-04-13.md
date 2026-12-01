Classification: Internal

# Fleet Weekly Sync: 2026-04-13

Owner: Sana Qureshi
Last updated: 2026-04-13

## Attendees
- Sana Qureshi
- Vikram Iyer
- Neha Bhatt

## Updates
- Demo: new robot status filters in the operator dashboard (FLEET-4103). Feedback was positive, small copy changes requested.
- Support asked for a clearer error message on task cancellation failures (FLEET-4177).
- Sprint velocity was steady; carry-over was mostly tickets waiting on external review.
- Flaky test `test_zone_assignment_retry` failed 3 times last week on CI; Sana to quarantine it and open FLEET-4173 to fix the underlying race.
- New joiner onboarding: laptop and access are ready; buddy assigned for the first two weeks.
- Dashboard alert for ECS task restarts tuned to fire only after 3 restarts in 10 minutes (FLEET-4162).

## Action items
- Everyone: review the open PRs older than two days.
- Sana: open follow-up ticket for the flaky test and share status next Monday.
- Sana: send the on-call swap summary to the team channel.

## Notes
Meeting held on Monday 2026-04-13, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

Reminder: demo slots on Thursday afternoon are open for anything user-facing.
