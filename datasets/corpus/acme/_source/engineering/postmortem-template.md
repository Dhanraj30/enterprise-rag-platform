Classification: Internal

# Postmortem Template

Owner: Sana Qureshi
Last updated: 2025-12-03

## When to write one
Write a postmortem after every Sev1 incident, within **5 business days** (see the incident-response-runbook), and for any Sev2 incident that affected customers or exposed a significant gap. Postmortems are **blameless**: we focus on systems and processes, not individuals.

## How to use this template
Copy the template into Confluence under "Postmortems" and name it `YYYY-MM-DD-short-title`. Share the draft in the war-room channel `#inc-<date>`, review it in a meeting, and publish the final version in `#engineering`.

## Template

### 1. Summary
Two or three sentences: what happened, who was affected, how long it lasted, and how it was resolved.

### 2. Timeline
Use IST timestamps. Include detection, first page, key decisions, mitigation, and resolution.

| Time (IST) | Event |
|---|---|
| 14:02 | Alert fired for elevated 5xx |
| 14:05 | On-call acknowledged |
| ... | ... |

### 3. Impact
Customers affected, number of robots impacted, duration, SLO and error budget consumed, and any data loss.

### 4. Root cause
The technical reason the failure happened. Use "five whys" to go beyond the first explanation.

### 5. Contributing factors
Conditions that made the incident more likely or worse: missing alerts, unclear runbooks, process gaps, recent changes, load.

### 6. What went well
Detection, collaboration, tooling, and fast decisions worth repeating.

### 7. What went poorly
Delays, confusion, missing documentation or approvals.

### 8. Action items
Every action must have an **owner and a due date** and a Jira ticket in the right project (`FLEET`, `FW` or `IT`).

| Action | Owner | Due date | Ticket |
|---|---|---|---|
| Add alert for ingest lag | Name | YYYY-MM-DD | FLEET-xxxx |

### 9. Lessons learned
Insights to share with other teams.

## Tips
- Keep the tone factual.
- Include graphs and links to dashboards.
- Review action items monthly until closed; unresolved items are raised at the engineering sync.
- If the incident exhausted the error budget, link to the slo-and-error-budget page and record the decision on feature freeze.

## FAQ
**Who owns the postmortem?**
The incident commander, though the scribe usually drafts the timeline.

**Do we share postmortems with customers?**
A customer-facing summary may be prepared; the internal version is not shared externally.
