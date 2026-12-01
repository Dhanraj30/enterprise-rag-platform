Classification: Internal

# On-Call Handbook

Owner: Sana Qureshi
Last updated: 2024-06-12

## Purpose
This handbook explains how on-call works for the Acme Fleet platform: who is on the rotation, what is expected, and how handovers are done.

## Rotation
- The rotation is **weekly** and consists of **5 engineers** from the Fleet team.
- There is one primary on-call engineer at a time and a secondary acting as backup.
- The schedule is kept in PagerDuty and shared in `#fleet-oncall`.

## Handover
**The on-call handover takes place every Monday at 10:00 IST.** The outgoing engineer covers:
- incidents and alerts from the past week,
- open follow-ups and Jira tickets,
- risky deploys planned for the coming week,
- known flaky alerts.

A summary is posted in `#fleet-oncall` after a short video call.

## Allowance
Engineers on the primary rotation receive an **on-call allowance of ₹6,000 per week**, paid with payroll in the following month.

## Responsibilities
- Acknowledge pages promptly and follow the incident-response-runbook. Sev1 pages must be answered within 5 minutes.
- Keep your laptop and phone with you, with the VPN configured.
- Triage alerts, mitigate customer impact and escalate to the Engineering Manager when needed.
- Contribute to the postmortem after Sev1 incidents.

## Swaps and leave
Swap shifts by agreement with another rotation member and update PagerDuty before the week begins.

## Escalation
| Step | Contact |
|---|---|
| 1 | Primary on-call |
| 2 | Secondary on-call |
| 3 | Engineering Manager, Fleet platform |
| 4 | CTO |

## FAQ
**What if I miss a page?**
PagerDuty escalates to the secondary after 5 minutes.

**Is the rotation voluntary?**
Fleet team engineers participate; new joiners shadow one rotation first.
