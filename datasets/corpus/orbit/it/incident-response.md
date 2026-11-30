Classification: Internal

# Incident Response

Owner: Lucía Fernández
Last updated: 2026-05-12

## Scope

This runbook covers incidents affecting Orbit Classroom, our LMS for high schools, including the web app, API, grading and assignment features, and billing through Stripe. It is used by engineers on call, support, and the Ops team.

## Severity levels

| Level | Definition | Examples | Response |
|---|---|---|---|
| Sev1 | Orbit Classroom unavailable or student data at risk | Login outage, data exposure | Page on-call via Opsgenie immediately |
| Sev2 | Major feature degraded for many schools | Assignment submission failing | Respond within 2 hours during business hours |
| Sev3 | Minor issue, workaround available | Cosmetic bug in reports | Handle in the normal support queue |

## Sev1 procedure

1. **Page.** Anyone who suspects a Sev1 triggers the Opsgenie "Sev1" alert. Opsgenie pages the primary on-call engineer, then the secondary if there is no acknowledgement.
2. **Declare.** The responder opens a dedicated Slack channel named `#inc-YYYYMMDD` and appoints an incident lead.
3. **Communicate.** The incident lead updates the public status page at `status.orbitclassroom.example` as soon as the problem is confirmed. Support posts a short note to affected district administrators.
4. **Mitigate.** Prefer rolling back to the last known good deploy on Vercel or turning off the responsible feature in LaunchDarkly over deploying a fix under pressure.
5. **Resolve.** Confirm that error rates and latency have returned to normal, update the status page, and close the Slack channel when resolved.
6. **Review.** Hold a blameless post-mortem within one week and publish the notes in the engineering wiki.

## Roles

- **Incident lead:** coordinates; does not debug.
- **Responder:** investigates and fixes.
- **Communications:** keeps the status page and customer messages current. Hannah Park (Head of Ops) is the default backup for this role.
- **Executive contact:** Lucía Fernández, CTO, is notified of every Sev1. Daniel Osei, CEO, is informed if the incident lasts more than one hour or if student data may be involved.

## Data incidents

If an incident may involve exposure of personal information about students or staff, tell the CTO right away. We assess our obligations under PIPEDA and, where relevant, FERPA for U.S. districts. Do not notify customers about a suspected breach until the CTO and Head of Ops have agreed the wording.

## Useful links

- Opsgenie schedules: see the "Orbit Engineering" team page.
- Status page: `status.orbitclassroom.example`.
- Vercel deployments dashboard and Supabase project dashboard: linked from the engineering wiki.

## FAQ

**Who is on call?** Check the Opsgenie schedule. Rotations are weekly.

**I am not an engineer but I see an outage. What do I do?** Trigger the Sev1 alert through the Opsgenie mobile app or the Slack `/opsgenie` command, then post in `#ops`.

**Do I need to wait for approval to roll back?** No. The on-call engineer may roll back immediately.
