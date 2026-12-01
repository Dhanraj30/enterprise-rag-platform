Classification: Internal

# Runbook: PostgreSQL on RDS

Owner: Sana Qureshi
Last updated: 2026-05-26

## Purpose
PostgreSQL 16 on Amazon RDS in `ap-south-1` stores fleet state, tasks, zones and customer configuration. The choice of PostgreSQL over DynamoDB is recorded in ADR-007. This runbook covers monitoring, recovery and common operational tasks.

## Dependencies
- RDS instance and read replica
- VPC security groups and subnets
- KMS key for storage encryption
- AWS Backup and RDS automated snapshots

## Dashboards
- CloudWatch: RDS CPU, connections, free storage, replica lag
- Grafana: slow query and lock monitoring
- Performance Insights

## Alerts
| Alert | Action |
|---|---|
| CPU > 80% for 15 min | Page on-call |
| Free storage < 20% | Ticket; expand storage |
| Replica lag > 60 s for 10 min | Page on-call |

**Recovery:** point-in-time recovery window is 35 days (automated snapshots). Restore into a new instance, validate, then repoint the application; never restore over the live instance. Production database access needs CTO approval and is time-boxed to 24 hours.

## Common failures
### Connection exhaustion
Find long-running transactions and idle connections; restart application tasks gradually.

### Slow queries after a deploy
Use Performance Insights to find the query and ask the author for an index or rollback.

### Replica lag
Check heavy write or long-running read queries on the replica.

### Disk filling
Check table and index bloat; expand storage while investigating.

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
