Classification: Internal

# Runbook: Kafka on MSK

Owner: Vikram Iyer
Last updated: 2026-06-09

## Purpose
Amazon MSK hosts the Kafka cluster used for robot telemetry and platform events. The choice of Kafka over RabbitMQ is recorded in ADR-012, driven by replay and throughput. The main topic is `fleet.telemetry.v2`.

## Dependencies
- MSK brokers across availability zones in `ap-south-1`
- AWS-managed cluster configuration and monitoring
- Producers such as the ingest service
- Consumers such as the telemetry consumer

## Dashboards
- CloudWatch: broker CPU, disk, under-replicated partitions
- Grafana: consumer lag and throughput per topic

## Alerts
| Alert | Action |
|---|---|
| Under-replicated partitions > 0 for 10 min | Page on-call |
| Broker disk > 75% | Ticket and review retention |
| Consumer lag high | See telemetry-consumer runbook |

## Common failures
### Broker maintenance causes rebalances
Expect brief disruption; verify consumers recover.

### Disk growth
Review topic retention and compaction, then expand storage if needed.

### Producer timeouts
Check broker health and network, then ingest service logs.

### Topic misconfiguration
Changes to partitions or retention need review from the Fleet team.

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
