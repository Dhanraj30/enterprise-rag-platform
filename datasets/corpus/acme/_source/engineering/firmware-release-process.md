Classification: Internal

# Firmware Release Process

Owner: Vikram Iyer
Last updated: 2026-02-16

## Overview
Acme robots run firmware written in **C++17** on **Zephyr RTOS** and built with **CMake**. Releases are delivered over the air (OTA) through the **Acme Beam** service. This document explains versioning, signing and rollout.

## Versioning
Firmware uses semantic versioning: **`MAJOR.MINOR.PATCH`**.
- MAJOR: incompatible changes (for example protocol changes needing coordinated backend updates)
- MINOR: new features, backwards compatible
- PATCH: bug fixes

Release candidates are tagged in the `acme-robotics` GitHub organisation and tracked in the Jira `FW` project.

## Build and test
1. Merge to `main` triggers a GitHub Actions build with CMake for each hardware target.
2. Unit tests and simulation tests run, followed by hardware-in-the-loop tests on the test rack.
3. Release candidates run on a pilot group of internal robots for at least 48 hours.
4. Firmware also publishes telemetry to the Fleet platform; any change to the telemetry payload requires the Fleet team's sign-off and a compatibility check. The details of the pipeline are in telemetry-pipeline.

## Signing
Every release image is **signed with the HSM-held key**. Robots verify the signature before installing an update and refuse unsigned images. Access to the signing step is limited to the release manager role and requires two-person approval.

## OTA rollout waves
Beam rolls out in three waves:
| Wave | Share of fleet | Minimum duration |
|---|---|---|
| 1 | **1%** | **at least 24 hours** |
| 2 | **10%** | **at least 24 hours** |
| 3 | **100%** | rest of fleet |

Each wave must run **at least 24 hours** before promotion, and promotion is a manual decision by the release manager after reviewing health dashboards.

## Rollback criteria
**Roll back if the battery-fault rate exceeds 0.5%** in the current wave. Other triggers include boot-loop detection, a spike in watchdog resets or a critical safety finding. Rollback re-installs the previous signed version and is announced in `#firmware`.

## Roles
- Release manager: rotates among firmware seniors, coordinated by Vikram Iyer
- Fleet liaison: from the Fleet team for compatibility
- QA lead: sign-off on test results

## Communication
Release notes go to the product team for inclusion in the customer-facing notes. Customers on all Acme Fleet plans receive OTA updates; see fleet-plans-and-pricing.

## FAQ
**Who can approve a hotfix?**
The Staff Engineer for firmware or the CTO.

**Can waves be skipped?**
No, not even for patches, unless the CTO signs off on an emergency fix.

**Where are builds stored?**
Versioned S3 buckets with signed manifests.
