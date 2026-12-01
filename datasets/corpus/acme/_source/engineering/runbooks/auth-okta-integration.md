Classification: Internal

# Runbook: Auth and Okta Integration

Owner: Arjun Mehta
Last updated: 2026-04-27

## Purpose
This runbook covers how Acme Fleet authenticates employees and customer users. Employees use Okta single sign-on, and Enterprise customers can use SSO with their own identity provider. The Fleet API validates tokens and caches signing keys.

## Dependencies
- Okta tenant and application configuration
- Fleet API token validation
- Redis for session and key caching

## Dashboards
- Grafana: authentication success rate and token validation errors
- Okta system log

## Alerts
| Alert | Action |
|---|---|
| Sign-in failure rate > 5% for 5 min | Page on-call |
| Token validation errors spike | Ticket and check key rotation |
| Okta API rate limit reached | Ticket to IT |

## Common failures
### Users cannot sign in via SSO
Check for a recent signing key rotation and refresh cached keys; see INC-2026-009.

### Single user locked out
Ask them to use the Okta self-service flow or raise an IT ticket.

### MFA enrolment issues
Direct to IT; two-factor authentication is mandatory for employee accounts.

### Expired application secret
Rotate through the secrets store and restart tasks.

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
