Classification: Internal

# Access Request Process

Owner: Arjun Mehta
Last updated: 2026-02-03

## Principle
Access at Acme Robotics follows least privilege: you receive the access you need for your work, no more, and only for as long as needed.

## How to request access
1. Open a ticket in the Jira **`IT` project** using the "Access request" type.
2. Fill in: system or resource, access level, business reason, and duration.
3. The ticket is routed to the **resource owner**, who is the **approver**. For GitHub repositories this is the repo owner; for the data warehouse it is the data lead; for AWS accounts it is the platform lead.
4. IT provisions the access after approval, normally within 1 working day.

## Production database access
Access to production databases is more tightly controlled:
- It requires **approval from the CTO** (Rohan Deshpande).
- Access is **time-boxed to 24 hours** and then revoked automatically.
- You need to cite a ticket (for example a `FLEET` incident ticket) and describe the queries you plan to run.
- Sessions are logged. Use read-only roles unless a write is explicitly approved.

## Access reviews
Resource owners review access lists every quarter. IT removes accounts of people who have moved teams or left.

## Roles and groups
Where possible, request a Okta group or GitHub team rather than individual permissions; this keeps the audit trail clean.

## Emergency access
During a Sev1 incident, the incident commander can request emergency access in the war room, and the CTO or deputy approves verbally with the ticket created afterwards within one business day. Emergency access still expires after 24 hours.

## SLAs
| Request type | Target |
|---|---|
| Standard SaaS or repository access | 1 working day after approval |
| AWS role | 2 working days |
| Production DB access | Same day once the CTO approves |

## FAQ
**Can my manager approve my GitHub access?**
No, the repo owner approves, though your manager can add comments to support the request.

**Can I extend the 24-hour production DB window?**
Create a new request; each request is independent.

**What if the resource owner is on leave?**
The delegate listed on the resource page approves; otherwise escalate to Arjun Mehta.

**How do I see my current access?**
Check Okta's "My apps" and the quarterly access review summary.
