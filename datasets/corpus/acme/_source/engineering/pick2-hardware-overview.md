Classification: Internal

# Acme Pick-2 Hardware Overview

Owner: Vikram Iyer
Last updated: 2026-01-12

## Summary
The Acme Pick-2 is the second-generation warehouse picking robot. It succeeds the Pick-1 with a higher payload, a longer battery life and improved perception. This document is the engineering reference for the Pick-2 hardware specifications.

## Key specifications
| Attribute | Pick-2 |
|---|---|
| **Payload** | **25 kg** |
| **Battery runtime** | **8 hours** |
| **Fast charge** | **80% in 45 minutes** |
| **Maximum speed** | **1.8 m/s** |
| **Perception** | **Lidar plus 2 depth cameras** |

## Mechanical overview
The chassis is a low-profile differential-drive base with an integrated lifting arm and a tote-handling gripper. The design emphasises serviceability: the battery pack, drive modules and sensor head can each be swapped in minutes by a technician with basic tools.

## Compute and software
- Main controller running Zephyr RTOS with firmware in C++17 (see firmware-release-process)
- A perception module that fuses lidar and depth-camera data for obstacle detection and shelf localisation
- Connectivity: Wi-Fi to the site network; the robot sends telemetry to Acme Fleet (see telemetry-pipeline)
- OTA updates delivered by Acme Beam

## Perception
The lidar provides a 360-degree view for navigation and safety zones. The two depth cameras cover the front and the gripper area, supporting tote detection and pose estimation. Sensor data is processed on the robot; only summaries and events are sent to the cloud.

## Power
The battery pack supports around 8 hours of operation under typical picking duty. Fast charging to 80% takes 45 minutes at a compatible charging dock, which allows opportunistic charging during breaks. Battery-health forecasting in Acme Fleet 4.3 uses telemetry from the pack to predict degradation.

## Safety
The robot has a safety-rated emergency stop, speed limiting near people and protected fields around the lidar. Safety behaviour is validated during each firmware release's hardware-in-the-loop tests.

## Maintenance
- Visual inspection of wheels and gripper at each shift change
- Sensor cleaning weekly
- Battery health checked monthly via Fleet dashboards
- Annual preventive service by Acme field engineers

## Comparison
For how Pick-2 compares to Pick-1, see the product document pick1-vs-pick2.

## FAQ
**Can Pick-2 use Pick-1 docks?**
No. Pick-2 uses a new dock design for fast charging.

**Who maintains this document?**
Vikram Iyer and the firmware team.
