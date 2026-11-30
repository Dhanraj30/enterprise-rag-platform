Classification: Internal

# Acme Fleet Customer FAQ (Support Reference)

Owner: Neha Bhatt
Last updated: 2026-06-18

This FAQ gives support and customer success staff approved answers to common customer questions. Use the wording below when replying.

## Data and security
**Where is our data stored?**
Customer data is stored **only in the AWS `ap-south-1` (Mumbai) region**. Data residency is limited to this region.

**Can we export our data?**
Yes. Data can be exported **via CSV or via the API** at any time. Enterprise customers can request scheduled exports through their CSM.

**Does Acme Fleet support SSO?**
SSO is included in the Enterprise plan only.

## Robot behaviour
**What happens if the robots lose their connection?**
**Robots keep working offline for up to 4 hours**, then must sync with Acme Fleet. After reconnecting, buffered data is uploaded in order and tasks are reconciled.

**How are robots updated?**
Firmware updates are delivered over the air through Acme Beam and are included in every plan. Updates are rolled out in stages to reduce risk.

**Which robots does Acme Fleet manage?**
Acme Pick-1 and Acme Pick-2. For specifications, see the product sheets and pick1-vs-pick2.

## Plans and billing
**What are the plans?**
Starter (up to 10 robots), Growth (up to 100) and Enterprise (unlimited). Pricing details are in fleet-plans-and-pricing; quote only from that document.

**How quickly will support respond?**
It depends on the plan; see support-slas. Enterprise customers receive a 1-hour response, 24x7, for Sev1 issues.

## Features
**Can I route tasks by area of the warehouse?**
Yes, using zone-based task routing (from Fleet 4.2).

**Can we see several sites together?**
Yes, with multi-site dashboards (from Fleet 4.4).

**Can the system predict battery wear?**
Battery-health forecasting arrived in Fleet 4.3.

## Handling questions you cannot answer
If a question is outside this FAQ (for example detailed legal terms or future products), do not guess. Create a ticket for the product team and tell the customer that you will follow up. Roadmap items must not be disclosed.

## Escalation
Support engineers escalate to the Fleet on-call engineer for Sev1 issues, and to Neha Bhatt for product questions.

## FAQ about this FAQ
**How often is it updated?**
Quarterly, or when a release changes an answer.

**Who approves changes?**
The product manager of Acme Fleet.
