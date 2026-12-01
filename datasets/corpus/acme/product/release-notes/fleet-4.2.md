Classification: Internal

# Acme Fleet 4.2 Release Notes

Owner: Neha Bhatt
Last updated: 2026-02-17

**Release month:** 2026-02
**Headline:** Zone-based task routing

## Overview
Fleet 4.2 adds zone-based task routing. Operators can define zones on the warehouse map, such as pick zones, charging areas and restricted aisles, and the router assigns tasks according to zone rules.

## What is new
- Define zones on the warehouse map with rectangular or polygon shapes.
- Routing assigns tasks according to zone rules, which reduces travel distance and congestion.
- Zones can be edited without stopping the fleet; changes apply to new tasks.
- New `/v1/zones` API endpoints.

## Availability and notes
Zone-based routing works with both Pick-1 and Pick-2 robots and is available on all plans.

## Known limitations
- Zone rules do not yet support time-based schedules.
- Overlapping zones follow the priority order shown in the editor.

## Upgrade guidance
Existing fleets continue to work without zones. No customer action is needed to upgrade. Releases are deployed to the Acme Fleet SaaS backend continuously, and a version number marks when a feature group became generally available. API changes are additive, and deprecations are announced at least 90 days in advance.

## Support notes
Point customers to the in-product "What's new" panel and share this page. Do not promise features beyond those listed here; roadmap questions go to the product team. Support response times follow the customer's plan.

## FAQ
**Does this release need any action from our team?**
No, unless stated above.

**Where can I see all 4.x releases?**
Each release has its own page in the release notes folder, from fleet-4.0 to the latest release.

**Does this affect robot firmware?**
Firmware is delivered separately over the air through Acme Beam.
