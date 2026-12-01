Classification: Internal

# Runbook: Billing Sync

Owner: Karan Shah
Last updated: 2026-05-20

## Purpose
The billing sync job collects monthly robot usage per customer plan and sends it to the billing provider. It runs nightly and at month end, and is operated by the Fleet team with Finance as the business owner.

## Dependencies
- PostgreSQL usage tables
- The billing provider API and its rate limits
- Fleet plan configuration (Starter, Growth, Enterprise)

## Dashboards
- Grafana: Billing sync run history and duration
- CloudWatch: scheduled task logs

## Alerts
| Alert | Action |
|---|---|
| Job did not start within 15 min of schedule | Ticket to Fleet team |
| Job failed twice in a row | Page on-call during business hours |
| Record count differs from expected by > 2% | Notify Finance |

## Common failures
### Rate-limit errors from the provider
Back off and rerun; see INC-2026-011 for an earlier delay.

### Missing usage for a customer
Check the plan assignment and robot activation dates.

### Duplicate records
The job is idempotent by period and customer; rerun after confirming the cause.

### Month-end timeouts
Rerun with a smaller batch size.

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
