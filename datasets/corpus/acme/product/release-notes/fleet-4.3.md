Classification: Internal

# Acme Fleet 4.3 Release Notes

Owner: Neha Bhatt
Last updated: 2026-05-19

**Release month:** 2026-05
**Headline:** Battery-health forecasting

## Overview
Fleet 4.3 introduces battery-health forecasting. A model uses robot telemetry to forecast pack degradation and the number of remaining useful charge cycles.

## What is new
- A battery-health score for each robot on the dashboard.
- Flags for packs that need service, with an estimated time window.
- A weekly summary email of robots at risk.
- Works with both Pick-1 and Pick-2 data.

## Availability and notes
Forecast accuracy improves with history. Plan for several weeks of telemetry before relying on the forecast for service planning.

## Known limitations
- Forecasts for newly added robots are labelled as low confidence.
- Forecasts are advisory and do not trigger automatic maintenance.

## Upgrade guidance
Upgrades are rolled out to all plans without customer action. Releases are deployed to the Acme Fleet SaaS backend continuously, and a version number marks when a feature group became generally available. API changes are additive, and deprecations are announced at least 90 days in advance.

## Support notes
Point customers to the in-product "What's new" panel and share this page. Do not promise features beyond those listed here; roadmap questions go to the product team. Support response times follow the customer's plan.

## FAQ
**Does this release need any action from our team?**
No, unless stated above.

**Where can I see all 4.x releases?**
Each release has its own page in the release notes folder, from fleet-4.0 to the latest release.

**Does this affect robot firmware?**
Firmware is delivered separately over the air through Acme Beam.
