Classification: Internal

# Runbook: Telemetry Consumer

Owner: Vikram Iyer
Last updated: 2026-05-08

## Purpose
The telemetry consumer reads robot telemetry from Kafka topic `fleet.telemetry.v2`, writes recent robot state into PostgreSQL and Redis, and feeds battery and alerting calculations. Robots send telemetry every 5 seconds, so a healthy consumer processes a steady stream with peaks in the hundreds of thousands of messages per second across the fleet.

## Dependencies
- Kafka (MSK) consumer group for the topic
- PostgreSQL and Redis for state
- Fleet API for alert delivery

## Dashboards
- Grafana: Kafka consumer lag by partition
- Grafana: processing latency and batch size
- CloudWatch: ECS task health

## Alerts
| Alert | Action |
|---|---|
| Consumer lag > threshold for 10 min | Page on-call |
| Rebalance count > 3 in 15 min | Page on-call |
| Processing error rate > 1% | Ticket, page if sustained |

## Common failures
### Growing lag
Check task count, batch processing time and database write latency. Scale consumers up to the partition count.

### Repeated rebalances
Check for batches exceeding `max.poll.interval.ms`; see INC-2026-007 for an earlier case.

### Stale robot state in dashboards
Confirm the consumer is running and inspect lag; data is retained in Kafka so processing catches up.

### Poison messages
Inspect the dead-letter topic and contact the ingest owner.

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
