Classification: Internal

# SLOs and Error Budget Policy (Acme Fleet API)

Owner: Sana Qureshi
Last updated: 2026-02-27

## Why SLOs
Service level objectives give the Fleet team and its stakeholders a shared definition of "reliable enough". They guide when we invest in reliability versus features.

## Objectives
| SLO | Target |
|---|---|
| **Availability** | **99.9% per calendar month** |
| **Latency** | **p95 of 300 ms** for `/v1/robots/*` endpoints |

Availability is measured as the proportion of successful requests (non-5xx) over total requests at the load balancer, excluding scheduled maintenance announced 7 days ahead. A 99.9% target allows roughly 43 minutes of downtime per 30-day month.

## Error budget
The error budget is the allowed unreliability: 0.1% for availability. Budget consumption is tracked on the SLO dashboard and reviewed in the Friday team meeting.

## Error budget policy
- **When the remaining error budget falls below 25%**, the team **freezes feature work** and focuses on reliability: fixing causes of recent incidents, improving alerts, capacity and testing.
- Releases during the freeze are limited to reliability fixes, security patches and changes approved by the Engineering Manager.
- Feature work resumes when the budget recovers above 25% or at the start of the next month's window, whichever comes first, with Engineering Manager confirmation.
- If the budget is exhausted, a postmortem-style review is held with the CTO.

## Alerting
- Burn-rate alerts page the on-call engineer when the budget is consumed too quickly (for example a 2% burn in one hour).
- Latency alerts trigger on sustained p95 above 300 ms for 10 minutes.

## What counts against the budget
- Outages and degradations caused by our deploys
- Dependency failures (database, Kafka) affecting API responses
- Excluded: customer-caused errors (4xx), planned maintenance, and outages of robot networks that are outside Acme's cloud

## Relationship with deploys
The canary and auto-rollback process (rollback on 5xx above 1%) protects the budget; see deployment-pipeline.

## Review
SLO targets are reviewed twice a year, alongside the performance cycle, by the Fleet team and Neha Bhatt for product alignment.

## FAQ
**Is this an SLA?**
No. SLOs are internal targets; customer-facing commitments are in support-slas.

**Who decides on a freeze?**
Sana Qureshi, based on the dashboard.

**Can the CTO override the freeze?**
Yes, for business-critical releases, and the decision is recorded.
