Classification: Internal

# Robot Telemetry Pipeline

Owner: Sana Qureshi
Last updated: 2026-01-30

## Overview
Telemetry is the stream of status data that robots send to Acme Fleet. It drives dashboards, alerts, battery-health forecasting and task routing. This document describes the path from robot to storage and consumers.

## Data flow
1. **Robots publish telemetry every 5 seconds** over MQTT to the Fleet **ingest service**.
2. The ingest service validates and authenticates messages (per-robot certificates), enriches them with robot and site metadata, and batches them.
3. The ingest service writes to the **Kafka topic `fleet.telemetry.v2`** on Amazon MSK.
4. Consumers read from Kafka: the time-series writer, the alerting service, the battery-health model and the dashboards API.

```
Robot --MQTT (every 5 s)--> Ingest service --> Kafka: fleet.telemetry.v2 --> consumers
```

## Topic versions
- **`fleet.telemetry.v2`** is the current topic.
- `fleet.telemetry.v1` was **deprecated on 2025-09-30**. New consumers must not subscribe to it, and any remaining producers or consumers should migrate.

## Message content
Each message includes robot ID, site ID, timestamp, position, speed, battery level and charge state, fault flags, firmware version and task state. Payloads are encoded as Protobuf with a schema registry; schema changes must be backwards compatible.

## Scale and design choices
- Peak throughput is around 200,000 messages per second across all robots.
- Kafka was chosen over RabbitMQ for replay and throughput; see adr-012-kafka.
- Topics are partitioned by robot ID to preserve ordering per robot.

## Offline behaviour
Robots buffer telemetry locally if they lose connectivity and send it in order once reconnected. Customers can expect robots to work offline for up to 4 hours before sync becomes necessary, per the customer FAQ.

## Monitoring
| Metric | Alert |
|---|---|
| Ingest lag | Page if consumer lag exceeds 60 seconds for 10 minutes |
| Message rejection rate | Warn at 1% |
| Missing heartbeats | Notify the site's dashboard when a robot is silent |

## Operations
- The ingest service runs on ECS Fargate in `ap-south-1`.
- Kafka retention is configured to allow replay for backfills.
- Questions go to `#fleet-team`.

## Related
The firmware side of telemetry is described in firmware-release-process; hardware information is in pick2-hardware-overview.

## FAQ
**Which topic should I consume?**
`fleet.telemetry.v2`.

**Can I change the message interval?**
Interval changes need a coordinated firmware release and a capacity review.
