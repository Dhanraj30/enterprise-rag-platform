Classification: Internal

# Incident Process
Owner: Farhan Siddiqui
Last updated: 2026-07-14

## Overview
This process covers production incidents affecting NimbusEdge services, the model-serving fleet, or customer data. It is designed to be simple: detect, page, stabilise, communicate, review.

## Paging
Incident paging runs through Opsgenie. Alerts from monitoring (latency, error rate, GPU saturation, queue depth) route to the primary on-call engineer for the Inference team. If the alert is not acknowledged in 10 minutes, Opsgenie escalates to the secondary, then to the CTO. Anyone in the company can trigger a manual page from the Opsgenie mobile app or by using the `/incident` Slack command.

On-call rotations are weekly, handing over on Monday at 11:00 IST. Swaps are done in Opsgenie, not by chat message alone.

## Severity levels
| Level | Definition | Target first response |
|---|---|---|
| SEV1 | Full outage or suspected customer data exposure | 15 minutes |
| SEV2 | Major degradation for several customers | 30 minutes |
| SEV3 | Minor degradation or single-customer issue | Next working day |

## Roles
- **Incident commander (IC):** the primary on-call unless handed off; owns decisions and timeline.
- **Communications lead:** posts updates to #incidents and drafts customer messages.
- **Scribe:** records actions with timestamps in the incident doc.

## Steps
1. Acknowledge the page and open an incident channel named `#inc-YYYYMMDD-short-name`.
2. Declare a severity level; it can be changed later.
3. Stabilise first: roll back the latest model or config, scale replicas, or shift traffic. Root cause comes later.
4. Post an update every 30 minutes for SEV1 and every hour for SEV2.
5. When resolved, announce the all-clear and assign a review owner.

## Customer communication
Customer success sends a notification for any SEV1 or SEV2 affecting an external customer. Messages state the impact, the mitigation and the next update time, and avoid speculating on cause.

## Post-incident review
A blameless review is held within five working days of a SEV1 or SEV2. It produces a timeline, contributing factors and action items with owners and dates, stored in the engineering wiki.

## FAQ
**What if I am unsure it is an incident?** Page anyway. A false alarm costs less than a late response.

**Does a failed model release count?** If it affects customers, yes. See the model release process for rollback steps.
