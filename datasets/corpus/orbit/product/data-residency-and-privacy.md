Classification: Internal

# Data Residency and Privacy

Owner: Hannah Park
Last updated: 2026-05-27

## Purpose

Schools and districts ask us where student data is stored and how it is protected. This document gives staff accurate answers for customer conversations, security questionnaires and support tickets. It is not legal advice. Contact Hannah Park before giving written commitments to a customer.

## Data residency

All production data for Orbit Classroom is stored in **Canada, in the ca-central-1 region**. That includes:

- The primary PostgreSQL database hosted on Supabase.
- Automated database backups.
- File uploads such as assignment attachments.

Application hosting runs on Vercel and is served from edge locations to reduce latency, but customer records are not persisted outside Canada. Billing data is processed by Stripe under Stripe's own terms; Orbit does not store full card numbers.

We do not offer a choice of other regions at this time. If a customer requires storage outside Canada, escalate to Lucía Fernández, CTO.

## Privacy frameworks

### PIPEDA

As a Canadian company, Orbit follows the Personal Information Protection and Electronic Documents Act (PIPEDA) and applicable provincial requirements. In practice this means:

- We collect only the personal information needed to provide the service.
- Schools remain responsible for their students' information; Orbit processes it on their behalf.
- Individuals can ask the school to access or correct their information, and we support the school in responding.
- Breaches that pose a real risk of significant harm are reported as required.

### FERPA

For customers in the United States, the Family Educational Rights and Privacy Act (FERPA) applies to the school or district. Orbit acts as a "school official" with a legitimate educational interest when it signs our data processing agreement. We:

- Use student records only to provide Orbit Classroom.
- Do not sell student data or use it for advertising.
- Do not disclose student records to third parties except sub-processors needed to run the service.

## Sub-processors

| Provider | Purpose |
|---|---|
| Supabase | Database hosting (ca-central-1) |
| Vercel | Web application hosting |
| Stripe | Payments |
| LaunchDarkly | Feature flags (no student data) |
| Opsgenie | Alerting (no student data) |

The current list is shared with customers on request, and we notify customers of material changes.

## Retention and deletion

Student data is deleted within 90 days of a customer's written request or contract end, subject to legal obligations. Backups age out as part of the normal cycle.

## FAQ

**Can we say the data never leaves Canada?** Say that it is stored in Canada; edge delivery of the web app means requests may pass through other locations.

**Who answers security questionnaires?** Hannah Park, with input from Lucía Fernández.

**Do you use student data to train AI models?** No.
