Classification: Internal

# Fleet Weekly Sync: 2026-05-18

Owner: Sana Qureshi
Last updated: 2026-05-18

## Attendees
- Sana Qureshi
- Vikram Iyer

Apologies: Neha Bhatt.

## Updates
- Firmware sync: Vikram reported that the latest build passes the bench suite; waiting on the field test slot.
- Dependency bumps for FastAPI and SQLAlchemy batched into FLEET-4238; review requested from two engineers.
- Cost review: CloudWatch log retention reduced on non-production log groups; small saving expected.
- FLEET-4146 (pagination cursor for `/v1/robots`) merged and deployed; no customer impact observed.
- Dashboard alert for ECS task restarts tuned to fire only after 3 restarts in 10 minutes (FLEET-4234).
- The weekly dependency vulnerability scan reported two low-severity findings; both tracked in FLEET-4143.

## Action items
- Sana: schedule the next knowledge-base migration session.
- Rohan: review the open architecture question and reply in the thread.
- Neha: confirm acceptance criteria for the open dashboard tickets.

## Notes
Meeting held on Monday 2026-05-18, 30 minutes, on video call. Next sync is the following Monday; agenda items can be added in the `#fleet-platform` channel before Friday.

AOB: no other business raised.

Reminder: demo slots on Thursday afternoon are open for anything user-facing.

Housekeeping: the team calendar now shows planned leave for the next four weeks.
