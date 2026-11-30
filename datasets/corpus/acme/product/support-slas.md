Classification: Internal

# Customer Support SLAs

Owner: Neha Bhatt
Last updated: 2026-04-22

## Purpose
This document explains the response-time commitments Acme makes to Acme Fleet customers, so that support, sales and customer success describe them consistently.

## First-response targets by plan
| Plan | Response commitment |
|---|---|
| **Starter** | **2 business days** |
| **Growth** | **8 business hours** |
| **Enterprise** | **1 hour, 24x7, for Sev1** issues |

For Enterprise customers, non-Sev1 tickets follow the business-hours response approach in their contract; the dedicated CSM coordinates.

## Business hours
Business hours are Monday to Friday, 09:00-18:00 IST, excluding Acme public holidays. The "business hours" clock pauses outside these times for Growth tickets.

## Severity definitions for customers
- **Sev1:** Acme Fleet is unavailable or robots cannot be controlled or updated at scale
- **Sev2:** A major feature is degraded
- **Sev3:** A question or minor issue

Severity is agreed with the customer when the ticket is raised. Support may re-classify if the impact differs from the description.

## How customers contact us
- The support portal (preferred) and email support
- Enterprise customers also receive a 24x7 phone number for Sev1
- In-product chat for Starter and Growth during business hours

## Internal handling
1. Support engineers triage and record the ticket in Jira.
2. For Sev1, support pages the on-call engineer through PagerDuty and follows the incident-response-runbook.
3. Status updates are sent to the customer at least every 30 minutes for Sev1 issues.
4. After resolution, an incident summary is shared with the customer for Sev1 events.

## Escalation
| Level | Contact |
|---|---|
| 1 | Support engineer |
| 2 | Fleet on-call engineer |
| 3 | Engineering Manager, Fleet platform |
| 4 | CTO |

## Exclusions
SLAs do not apply to issues caused by customer network outages, third-party integrations outside Acme's control, or hardware damage. Planned maintenance is communicated in advance.

## FAQ
**Does the 2 business days for Starter mean resolution?**
No. It is first response, not resolution.

**Can a Growth customer buy 24x7 support?**
Not as a standard option; they can discuss moving to Enterprise.

**Where are SLO targets for the API?**
See slo-and-error-budget; these are internal and not customer SLAs.
