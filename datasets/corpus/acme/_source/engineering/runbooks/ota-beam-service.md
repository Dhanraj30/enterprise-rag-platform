Classification: Internal

# Runbook: OTA Beam Service

Owner: Vikram Iyer
Last updated: 2026-04-02

## Purpose
Acme Beam delivers signed over-the-air firmware updates to robots. It stores release artefacts, tracks rollout waves and exposes state to the Fleet backend. Rollouts proceed in waves of 1 %, 10 % and 100 %, each lasting at least 24 hours, and are rolled back automatically if the battery-fault rate exceeds 0.5 %.

## Dependencies
- S3 bucket holding signed firmware artefacts
- HSM-backed signing key (build pipeline only)
- PostgreSQL for rollout state
- Fleet API for robot inventory

## Dashboards
- Grafana: Beam rollouts (wave progress, battery-fault rate, download failures)
- CloudWatch: ECS service health
- Grafana: artefact download latency

## Alerts
| Alert | Action |
|---|---|
| Battery-fault rate > 0.5% during a wave | Automatic rollback and page on-call |
| Download failures > 3% for 10 min | Page on-call |
| Rollout stuck for > 2 h | Ticket to firmware team |

## Common failures
### Rollback did not trigger
Check the metric pipeline feeding the fault rate and trigger a manual rollback from the Beam admin console.

### Robots not picking up the update
Confirm robot online state and that the robot is in the current wave cohort.

### Signature verification failures on robots
Do not retry blindly; stop the wave and contact Vikram Iyer. Signing is handled in the build pipeline.

### Artefact download slow
Check S3 and network metrics; throttle wave size if needed.

## Escalation
1. Primary on-call engineer, paged through PagerDuty.
2. Secondary on-call engineer.
3. Engineering Manager, Fleet platform (Sana Qureshi).
4. CTO (Rohan Deshpande) for Sev1 incidents that need executive involvement.

Sev1 means production is down or there is a data breach; the on-call engineer must respond within 5 minutes and post updates every 30 minutes in the war room channel. Sev2 is degraded service with a 4-hour response, and Sev3 is minor with a next-business-day response. Follow the incident-response-runbook for the full process.

## Change management
- Changes that affect this service go through the normal code review rules: at least one approval, and two for `fleet-core` and anything under `infra/`.
- Avoid risky changes in the deploy freeze, which covers the last 2 business days of each quarter.
- Announce planned maintenance in `#fleet-oncall` at least one business day ahead and note it in the PagerDuty schedule.
- After any incident involving this service, update this runbook with what was learned and link the postmortem.

## FAQ
**Who owns this runbook?**
The owner listed at the top maintains it, but any on-call engineer should fix errors they find.

**Where do I raise a follow-up?**
Create a ticket in the `FLEET` Jira project and mention it in `#fleet-oncall`.

**Can I make a production change without a second person?**
For emergency mitigation during a Sev1 you may, but record the change in the incident channel and review it afterwards.

## Routine checks
- Review dashboards and alert noise at the start of each on-call week.
- Confirm access (VPN, AWS via `aws-vault`, PagerDuty) before your shift.
- Record changes to this runbook in the pull request that changes the behaviour it describes.

## Related documents
See the oncall-handbook-v2, slo-and-error-budget and the postmortem-template for context. This service is part of the Acme Fleet platform.
