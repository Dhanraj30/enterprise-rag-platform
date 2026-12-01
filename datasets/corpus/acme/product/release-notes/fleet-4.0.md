Classification: Internal

# Acme Fleet 4.0 Release Notes

Owner: Neha Bhatt
Last updated: 2025-05-20

**Release month:** 2025-05
**Headline:** General availability of the multi-robot task queue

## Overview
Fleet 4.0 makes the multi-robot task queue generally available. Operators can now submit tasks to a shared queue and let Acme Fleet assign each task to the most suitable available robot, instead of assigning tasks robot by robot.

## What is new
- A single shared queue per site, with priorities (normal, high, urgent).
- Automatic assignment based on robot availability, battery level and distance to the pick location.
- Queue view in the operator dashboard showing waiting, active and completed tasks.
- New `/v1/tasks` API endpoints for creating, listing and cancelling tasks.

## Availability and notes
The queue was available to selected customers in preview during the earlier 3.x releases. In 4.0 it is available on all plans.

## Known limitations
- Task priorities are fixed at three levels.
- Tasks cannot yet be restricted to specific areas of a warehouse.

## Upgrade guidance
Existing robot-by-robot assignment keeps working. No customer action is needed. Releases are deployed to the Acme Fleet SaaS backend continuously, and a version number marks when a feature group became generally available. API changes are additive, and deprecations are announced at least 90 days in advance.

## Support notes
Point customers to the in-product "What's new" panel and share this page. Do not promise features beyond those listed here; roadmap questions go to the product team. Support response times follow the customer's plan.

## FAQ
**Does this release need any action from our team?**
No, unless stated above.

**Where can I see all 4.x releases?**
Each release has its own page in the release notes folder, from fleet-4.0 to the latest release.

**Does this affect robot firmware?**
Firmware is delivered separately over the air through Acme Beam.
