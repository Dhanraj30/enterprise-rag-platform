Classification: Internal

# Acme Fleet 4.x Release Notes

Owner: Neha Bhatt
Last updated: 2026-08-28

## Overview
This document summarises the headline changes in the Acme Fleet 4.x series. Releases are deployed continuously to the SaaS backend; a version number marks when a feature group became generally available.

## Fleet 4.2 (February 2026)
**Zone-based task routing**
- Operators can define zones in a warehouse map (for example pick zones, charging areas, restricted aisles).
- The router assigns tasks according to zone rules, reducing travel distance and congestion.
- Zones can be edited without stopping the fleet; changes apply to new tasks.
- API: new `/v1/zones` endpoints.

## Fleet 4.3 (May 2026)
**Battery-health forecasting**
- A model uses telemetry to forecast pack degradation and the number of remaining useful cycles.
- Dashboards show a battery-health score per robot and flag packs that need service.
- Operators receive weekly summaries of robots at risk.
- Works with both Pick-1 and Pick-2 data.

## Fleet 4.4 (August 2026)
**Multi-site dashboards**
- A single view of several warehouses for customers with multiple locations.
- Roll-up metrics: fleet availability, tasks completed, charging utilisation.
- Role-based access per site, with SSO for Enterprise customers.

## Summary table
| Version | Release month | Headline feature |
|---|---|---|
| 4.2 | 2026-02 | Zone-based task routing |
| 4.3 | 2026-05 | Battery-health forecasting |
| 4.4 | 2026-08 | Multi-site dashboards |

## Compatibility and upgrades
No customer action is needed for upgrades; they are rolled out to all plans. API changes are additive. Deprecations are announced at least 90 days in advance.

## Known limitations
- Zone rules support rectangular and polygon shapes, but not time-based schedules yet.
- Battery forecasts need at least several weeks of telemetry to reach full accuracy.
- Multi-site dashboards refresh at a lower rate than single-site live views.

## Support notes
Support should point customers to the in-product "What's new" panel and share the relevant section of this document, but should not promise features beyond what is listed here. For roadmap questions, escalate to the product team.

## FAQ
**Which version introduced battery forecasting?**
4.3, in May 2026.

**Is 4.4 available to Starter customers?**
Yes, multi-site views are available on all plans, though SSO-based access is Enterprise only.

**Where is the OTA for robots documented?**
In firmware-release-process (internal).
