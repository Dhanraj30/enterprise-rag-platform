Classification: Internal

# Software Approval Process

Owner: Arjun Mehta
Last updated: 2026-03-18

## Purpose
New software and SaaS tools can create security, privacy and cost risks. This process makes sure tools used at Acme Robotics are reviewed before they touch company or customer data.

## When approval is needed
- **Anything that processes customer data** must go through a security review.
- Any new SaaS tool that needs company credentials, Okta SSO, or integrates with GitHub, Slack, AWS or Jira.
- Browser extensions and AI tools that read company documents.
- Tools that will be paid for with company funds above the team's discretionary limit.

Tools already in the approved catalogue (Slack, GitHub, Jira, Confluence, 1Password, Okta, PagerDuty and similar) do not need a new review.

## How to request
1. Create a Jira ticket in the `IT` project of type **`IT-SECREV`** (security review).
2. Provide the product name, vendor, purpose, data involved, hosting location and the owner.
3. Attach the vendor's security documentation if available.
4. IT & Security reviews architecture, authentication, encryption, data residency and vendor reputation.

## Service level
**The review SLA is 10 business days** from a complete submission. Incomplete requests pause the clock until the requester supplies the missing information.

## Possible outcomes
| Outcome | Meaning |
|---|---|
| Approved | May be used for the stated purpose |
| Approved with conditions | Use only with specific settings, such as SSO enabled |
| Rejected | Not allowed; alternatives suggested |

## Data residency
Where tools store Acme Fleet customer data, the data must remain compatible with our commitment that customer data resides in `ap-south-1`. Tools that cannot meet this cannot be used with customer data.

## After approval
IT adds the tool to the catalogue, configures SSO via Okta where possible, and tracks the renewal date. Owners must tell IT when the tool is no longer used.

## Shadow IT
Using unapproved tools with customer data is a policy violation under the code of conduct. If you realise you have done so, report it to IT; remediation is preferred over blame.

## FAQ
**Does a free trial need approval?**
Yes, if you will use company or customer data. Without data, you can try it, but do not sign in with your Okta account.

**Can I use open-source libraries?**
Libraries in the codebase follow engineering practices and dependency scanning; no `IT-SECREV` is needed.

**Who approves purchases?**
Your manager and Finance, separately from the security review.
