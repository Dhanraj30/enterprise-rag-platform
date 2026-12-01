Classification: Internal

# ADR-007: PostgreSQL for Fleet State

Owner: Rohan Deshpande
Last updated: 2025-08-14
Status: Accepted

## Context
Acme Fleet stores the state of robots, sites, tasks, zones and customer configuration. We needed a primary datastore for this fleet state when we designed the second generation of the platform. The leading candidates were **Amazon DynamoDB** and **PostgreSQL** (on Amazon RDS).

Requirements:
- Queries across entities (for example "all robots at site X with battery below 20% and a pending task")
- Transactions when assigning tasks so that two robots are not given the same pick
- Predictable cost and operations in `ap-south-1`
- A mature ecosystem for migrations and tooling in Python

## Options considered
| Option | Pros | Cons |
|---|---|---|
| DynamoDB | Elastic scale, low operations, single-digit ms reads | Hard relational queries, limited multi-item transactions, access patterns must be known up front |
| PostgreSQL (RDS) | Rich SQL, joins, strong transactions, constraints, mature tooling | Vertical scaling limits, needs capacity planning |

## Decision
**We chose PostgreSQL over DynamoDB for fleet state** because of **relational queries and transactions**. Fleet data is inherently relational (customers, sites, robots, tasks, zones), and the product relies on ad-hoc filtering and joins in dashboards and routing. Transactions give us correctness guarantees for task assignment.

We run PostgreSQL 16 on RDS with automated snapshots (see backup-and-restore).

## Consequences
- Positive: simpler data model, faster feature development, constraint enforcement, easy reporting.
- Negative: scale-out is harder; high-volume time-series data must not go in PostgreSQL. Telemetry goes through Kafka and a dedicated time-series store instead (see adr-012-kafka and telemetry-pipeline).
- We accept the operational duty of capacity planning, read replicas and connection pooling.
- Migrations are managed through versioned scripts and must be backward compatible with the previous release.

## Follow-ups
1. Introduce read replicas for dashboards when load requires.
2. Review partitioning for large tables annually.
3. Revisit the decision if a multi-region requirement appears.

## Review
Decision made by the Fleet team and CTO. Reviewed at the architecture meeting.
