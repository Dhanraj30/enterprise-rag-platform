Classification: Internal

# Laptop and Device Management

Owner: Arjun Mehta
Last updated: 2026-03-05

## Scope
All laptops issued by Acme Robotics are managed devices. This document explains the baseline configuration, encryption requirement, and what to do if your laptop is lost, stolen or needs repair.

## Hardware
- **Engineers:** MacBook Pro 14"
- **Other roles:** MacBook Air
- Laptops are refreshed roughly every four years, or earlier if the device fails.

## Encryption
**FileVault full-disk encryption is mandatory** on every laptop. Devices without FileVault are marked non-compliant and lose access to Okta-protected apps. The recovery key is escrowed in the MDM system, not held by the user.

## Mobile device management
Acme uses **Kandji** as its MDM. Kandji:
- enforces FileVault, a screen lock of 5 minutes or less, and the macOS firewall
- installs approved apps and security updates
- reports compliance to Okta so non-compliant devices can be blocked
- allows IT to lock or wipe a device remotely when it is lost

You must not remove the Kandji profile. Doing so is a policy violation.

## Software
- Standard tooling (Slack, 1Password, WireGuard, browser, Docker Desktop for engineers) is pushed automatically.
- Other software requires approval; see software-approval.
- Admin rights are not granted by default. Engineers can use a self-service app to elevate permissions temporarily.

## Updates
macOS updates should be installed within 14 days of release. Kandji nudges you, and after the deadline an update may be forced.

## Lost or stolen devices
1. Report immediately on `#security` or by calling the IT desk.
2. IT will lock and, if necessary, wipe the device.
3. File a police report if stolen and share the copy with IT.
4. A replacement is issued after review.

## Returning devices
On leaving the company, return the laptop on or before your last working day. IT wipes it and removes it from Kandji.

## Personal use
Reasonable personal use is allowed, but personal files may be removed during a wipe. Back up personal data elsewhere.

## FAQ
**Can I install Linux or dual boot?**
No. Managed macOS is the standard.

**Can I connect personal devices to the corporate network?**
Guest Wi-Fi is available; the internal network is for managed devices.

**What if my laptop is non-compliant?**
Open Kandji Self Service and follow the fix prompts, or contact IT.
