Classification: Internal

# Incident Response Runbook

Owner: Arjun Mehta
Last updated: 2026-04-02

## Purpose
This runbook describes how Acme Robotics classifies and responds to production incidents and security events affecting Acme Fleet, the Acme Beam OTA service and supporting infrastructure.

## Severity levels
| Level | Definition | Response |
|---|---|---|
| **Sev1** | Production down, or a data breach | Page the on-call engineer via **PagerDuty within 5 minutes** |
| **Sev2** | Degraded service | **4-hour response** |
| **Sev3** | Minor issue | Next business day |

## Sev1 procedure
1. **Page on-call** through PagerDuty within 5 minutes of detection.
2. Create a war-room Slack channel named **`#inc-<date>`** (for example `#inc-2026-04-02`).
3. Assign roles: incident commander, communications lead and scribe.
4. **Post a status update every 30 minutes** in the war room until resolved.
5. Mitigate first (rollback, scale up, failover), then investigate.
6. When stable, announce resolution and keep the channel open for follow-ups.
7. **Hold a post-mortem within 5 business days**, using the template in the engineering docs.

## Sev2 procedure
The on-call engineer acknowledges and begins work within 4 hours. A dedicated channel may be created at the incident commander's discretion. A post-mortem is optional but recommended when a customer was affected.

## Sev3 procedure
Create a Jira ticket in the relevant project and handle it the next business day.

## Security incidents
If a suspected breach or lost device is involved, treat it as Sev1 and add Arjun Mehta (Head of IT & Security) to the war room. Preserve logs and do not delete evidence. Legal and communications decisions on customer notification are made by the CTO and CEO.

## Communication
- Internal: war-room updates and a summary in `#engineering`.
- Customers: status communications are drafted by the communications lead and reviewed by the incident commander. Acme Fleet support SLAs for Sev1 on the Enterprise plan are described in the support-slas document.

## Tools
PagerDuty for paging, Slack for coordination, Jira (`FLEET` or `IT`) for follow-up actions, and the AWS console for diagnostics.

## FAQ
**Who decides the severity?**
The first responder, adjusted by the incident commander. When unsure, choose the higher level.

**Can severity change?**
Yes; record changes in the timeline.

**Who runs the post-mortem?**
The incident commander, with the scribe preparing the timeline.

**What counts as production down?**
Customers cannot reach core Fleet APIs or robots cannot receive tasks.
