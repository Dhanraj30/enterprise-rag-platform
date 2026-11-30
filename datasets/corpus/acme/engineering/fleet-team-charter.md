Classification: Internal

# Fleet Team Charter

Owner: Sana Qureshi
Last updated: 2026-03-20

## Mission
The Fleet team builds and runs **Acme Fleet**, the SaaS platform that lets warehouse operators monitor, task and update fleets of Acme Pick robots. We aim for a reliable, observable, and easy-to-use control plane.

## Scope
- Fleet backend APIs (`/v1/robots/*` and related services) in Python 3.12 / FastAPI
- The telemetry ingest service and Kafka topics
- Task routing and scheduling
- Integration with the Acme Beam OTA service
- Customer-facing dashboards (in partnership with the product team)

Firmware for the robots is owned by the Robotics firmware team; we collaborate on interfaces and release timing.

## Team
- Manager: Sana Qureshi
- Engineers: 6 on the on-call rotation, plus a product manager (Neha Bhatt) as a close partner
- Stakeholders: CTO Rohan Deshpande

## Ways of working
- Trunk-based development; PRs reviewed within one business day (see branching-and-code-review).
- Weekly planning on Tuesday, our office anchor day, with a Friday demo.
- Deploys via the standard pipeline; we follow the quarter-end freeze.
- Decisions of lasting importance are written as ADRs (for example ADR-007 and ADR-012).

## On-call
The team operates a weekly rotation with 6 engineers. **The on-call handover is on Monday at 09:30 IST**, led by the outgoing engineer. The on-call allowance is ₹8,000 per week. The detail of expectations is in the on-call handbook.

## Service levels
We commit to the Acme Fleet API objectives: 99.9% monthly availability and a p95 latency of 300 ms for `/v1/robots/*`. When the error budget drops below 25% remaining we freeze feature work in favour of reliability; see slo-and-error-budget.

## Communication
| Channel | Use |
|---|---|
| `#fleet-team` | Day-to-day discussion |
| `#fleet-oncall` | Pages, handovers |
| `#deploys` | Deployment notices |
| Jira `FLEET` | Work tracking |

## Team principles
1. Customers first: reliability before features when the budget is low.
2. Write things down: ADRs, runbooks, postmortems.
3. Blameless culture.
4. Small, frequent changes.
5. Share ownership of operations.

## Success measures
SLO attainment, deployment frequency, mean time to recovery, and customer-reported issues per month.

## FAQ
**Who prioritises the backlog?**
Sana Qureshi with Neha Bhatt.

**How do other teams request work?**
Create a `FLEET` ticket and mention the team in `#fleet-team`.
