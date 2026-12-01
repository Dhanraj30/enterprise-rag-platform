Classification: Internal

# On-Call Handbook

Owner: Sana Qureshi
Last updated: 2026-03-14
Effective: 2026-03-01
Supersedes oncall-handbook-v1 (2024-06)

## Purpose
This handbook explains how on-call works for the Acme Fleet platform: who is on the rotation, what is expected, and how handovers are done.

## Rotation
- The rotation is **weekly** and consists of **6 engineers** from the Fleet team.
- There is one primary on-call engineer at a time, and a secondary who acts as backup.
- The schedule is maintained in PagerDuty and shared in `#fleet-oncall`.

## Handover
**The on-call handover takes place every Monday at 10:00 IST.** The outgoing engineer walks the incoming engineer through:
- incidents and alerts from the past week,
- open follow-ups and Jira tickets,
- any risky deploys planned for the coming week,
- known flaky alerts and runbook updates.

The handover is held on a short video call and a summary is posted in `#fleet-oncall`.

## Allowance
Engineers on the primary rotation receive an **on-call allowance of ₹8,000 per week**. It is paid with payroll in the following month.

## Responsibilities
- Acknowledge pages promptly and follow the incident-response-runbook. Sev1 pages must be answered within 5 minutes.
- Keep your laptop and phone with you, with the VPN configured.
- Triage alerts, mitigate customer impact, and escalate to the Engineering Manager or CTO when needed.
- Update the incident channel every 30 minutes during Sev1.
- Write or contribute to the postmortem after Sev1 incidents.

## Swaps and leave
Swap shifts by agreement with another rotation member and update PagerDuty before the week begins. Do not take unplanned leave during your week; arrange a swap beforehand.

## Escalation
| Step | Contact |
|---|---|
| 1 | Primary on-call |
| 2 | Secondary on-call |
| 3 | Engineering Manager, Fleet platform |
| 4 | CTO |

## Alert hygiene
Alerts should be actionable. If an alert fires without needing action, raise a ticket to tune or remove it. Review the alert list monthly.

## Tips for a quiet week
- Read recent postmortems.
- Check dashboards for the SLOs; see slo-and-error-budget.
- Verify that your PagerDuty notifications work before the shift.

## FAQ
**What if I miss a page?**
PagerDuty escalates to the secondary after 5 minutes.

**Do I work normal hours during on-call?**
Yes, but prioritise operational tasks.

**Is the rotation voluntary?**
Fleet team engineers participate; new joiners shadow for one full rotation before joining.
