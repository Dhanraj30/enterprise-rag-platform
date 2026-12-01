Classification: Internal

# Runbook: Ingest Service

Owner: Sana Qureshi
Last updated: 2026-03-30

## Purpose
The ingest service receives MQTT telemetry from robots, validates and normalises each message and publishes it to the Kafka topic `fleet.telemetry.v2`. It runs on ECS Fargate in `ap-south-1` and is reachable at `ingest.acme-robotics.internal`.

## Dependencies
- MQTT broker endpoint and its TLS certificate
- Kafka (MSK) topic `fleet.telemetry.v2`
- Okta-issued device credentials checked at connect time
- Redis for per-robot rate limiting

## Dashboards
- Grafana: Ingest overview (connections, messages per second, publish latency)
- CloudWatch: ECS service CPU, memory and task count
- Grafana: Kafka producer error rate

## Alerts
| Alert | Action |
|---|---|
| Connection failures > 5% for 5 min | Page on-call |
| Publish error rate > 1% for 5 min | Page on-call |
| Certificate expires in < 21 days | Ticket to Fleet team |

## Common failures
### Robots cannot connect
Check the TLS certificate expiry and the load balancer target health. A past incident was caused by an expired certificate (see INC-2026-003).

### Messages accepted but not appearing downstream
Check Kafka producer errors and broker health, then the telemetry-consumer runbook.

### High memory on tasks
Restart one task at a time; check for a burst of large payloads from a single robot.

### Validation rejections spike
Usually a firmware release changed a field; compare with the latest firmware notes and contact Vikram Iyer.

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
