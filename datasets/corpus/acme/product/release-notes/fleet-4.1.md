Classification: Internal

# Acme Fleet 4.1 Release Notes

Owner: Neha Bhatt
Last updated: 2025-10-14

**Release month:** 2025-10
**Headline:** Single sign-on for Enterprise

## Overview
Fleet 4.1 adds single sign-on (SSO) for Enterprise customers, so operators can sign in with their company identity provider instead of separate Acme Fleet passwords.

## What is new
- SSO support for common identity providers using standard protocols.
- Just-in-time user creation on first sign-in.
- Role mapping from identity provider groups to Fleet roles.
- Session timeout settings that administrators can configure.

## Availability and notes
SSO is part of the Enterprise plan, together with the dedicated customer success manager. Starter and Growth customers continue to use email and password sign-in.

## Known limitations
- Group-to-role mapping applies at sign-in; role changes take effect at the next sign-in.
- Per-site role restrictions are planned for a later release.

## Upgrade guidance
Enterprise administrators can request SSO setup through their customer success manager. Releases are deployed to the Acme Fleet SaaS backend continuously, and a version number marks when a feature group became generally available. API changes are additive, and deprecations are announced at least 90 days in advance.

## Support notes
Point customers to the in-product "What's new" panel and share this page. Do not promise features beyond those listed here; roadmap questions go to the product team. Support response times follow the customer's plan.

## FAQ
**Does this release need any action from our team?**
No, unless stated above.

**Where can I see all 4.x releases?**
Each release has its own page in the release notes folder, from fleet-4.0 to the latest release.

**Does this affect robot firmware?**
Firmware is delivered separately over the air through Acme Beam.
