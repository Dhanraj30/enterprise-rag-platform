Classification: Internal

# Runbook: Fleet API

Owner: Sana Qureshi
Last updated: 2026-04-14

## Purpose
The Fleet API is the main customer-facing backend written in Python 3.12 and FastAPI. It serves `/v1/robots/*`, zones, tasks and dashboard data from PostgreSQL and Redis, and runs on ECS Fargate. The availability SLO is 99.9 % monthly and the p95 latency target for `/v1/robots/*` is 300 ms.

## Dependencies
- PostgreSQL 16 on RDS
- Redis for caching and rate limits
- Kafka for task and robot events
- Okta for authentication

## Dashboards
- Grafana: Fleet API golden signals (rate, errors, p50/p95/p99 latency)
- CloudWatch: ECS tasks, CPU and memory
- Grafana: RDS connections and slow queries

## Alerts
| Alert | Action |
|---|---|
| p95 latency > 250 ms for 10 min | Scale out, then investigate |
| 5xx rate > 1% for 5 min | Page on-call; auto rollback may already have started |
| Error budget < 25% remaining | Notify Engineering Manager; feature freeze applies |

**Scaling rule:** scale out when p95 > 250 ms for 10 minutes (SLO is 300 ms). Add tasks through the ECS service desired count in steps of two and watch the dashboard for ten minutes before adding more.

## Common failures
### High latency
Apply the scaling rule, then check slow queries, cache hit rate and recent deploys.

### 5xx after a deploy
The pipeline rolls back automatically on a 5xx rate above 1 %. Confirm rollback completed and open an incident if customers are affected.

### Database connection exhaustion
Check the connection pool settings and long-running transactions; restart tasks gradually.

### Authentication errors
See the auth-okta-integration runbook.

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
