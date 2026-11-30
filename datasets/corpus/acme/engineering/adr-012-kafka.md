Classification: Internal

# ADR-012: Kafka for Telemetry Streaming

Owner: Rohan Deshpande
Last updated: 2025-09-05
Status: Accepted

## Context
Robots send telemetry continuously to Acme Fleet, and many services want to consume it: dashboards, alerting, battery forecasting and analytics. We needed a message broker between the ingest service and its consumers. Two options were evaluated: **Apache Kafka** (via Amazon MSK) and **RabbitMQ**.

The system must support:
- Very high throughput: about **200,000 messages per second at peak**
- Multiple independent consumers of the same stream
- **Replay** of past data for backfills and new consumers
- Ordering per robot

## Options considered
| Criterion | Kafka (MSK) | RabbitMQ |
|---|---|---|
| Throughput | Very high; log-based, partitioned | Lower at this scale; broker can become a bottleneck |
| Replay | Native: consumers re-read from an offset | Messages are removed once consumed (streams plugin aside) |
| Multiple consumers | Consumer groups, independent offsets | Requires fan-out exchanges and queues per consumer |
| Operations | Managed through MSK; partition planning needed | Simpler to run; clustering needs care |
| Routing flexibility | Topic-based | Rich exchange routing |

## Decision
**We chose Kafka over RabbitMQ for telemetry** because of **replay and throughput**. Replay lets us rebuild derived stores and onboard new consumers without asking robots to resend data. Throughput headroom protects us as fleets grow.

Topics are partitioned by robot ID. The current topic is `fleet.telemetry.v2`; the previous version was deprecated on 2025-09-30.

## Consequences
- Positive: durable log, scalable consumers, simpler backfills.
- Negative: more operational complexity than RabbitMQ; the team must manage partitions, retention and consumer lag.
- RabbitMQ remains acceptable for low-volume work queues if needed in the future, but telemetry stays on Kafka.
- Retention is configured to support the replay window needed by consumers.

## Related
See telemetry-pipeline for the data flow, and adr-007-postgres for how fleet state is stored separately.

## Review
Reviewed by the Fleet team, Rohan Deshpande and the platform lead.
