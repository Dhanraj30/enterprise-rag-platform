Classification: Internal

# Security Basics for Everyone
Owner: Farhan Siddiqui
Last updated: 2026-06-03

## Why this matters
Nimbus handles customer imagery, labelled datasets and proprietary model weights. A single leaked checkpoint or customer image set could damage the company. This guide lists the minimum habits expected of every employee, regardless of team.

## Accounts and access
- Use the company single sign-on for every tool. Do not create separate accounts with your work email.
- Multi-factor authentication is mandatory; hardware security keys are issued to engineers with production access.
- Passwords live in the company password manager. Never reuse a personal password.
- Access is granted on a least-privilege basis and reviewed every quarter by the CTO's office.

## Devices
- Only company-managed laptops may access source code, datasets or the cloud console.
- Full-disk encryption and automatic screen lock (5 minutes) are enforced.
- Report a lost or stolen device to security@nimbusvision.example immediately; do not wait until the next working day.
- Personal USB drives are blocked on laptops used in the GPU lab.

## Data handling
| Data class | Examples | Rules |
|---|---|---|
| Public | Marketing site, SDK docs | No restriction |
| Internal | Policies, roadmaps | Share inside Nimbus only |
| Confidential | Customer images, annotation sets | Stored only in approved GCP buckets; no local copies |
| Restricted | Production model weights, signing keys | Named-person access; every access logged |

Customer data must remain in the regions described in the data residency document.

## Phishing and social engineering
Forward suspicious emails to security@nimbusvision.example using the "Report phishing" button. Never share one-time codes, even with someone claiming to be from IT. IT will never ask for your password.

## Source code and secrets
- No secrets in repositories. Pre-commit hooks scan for keys; use the secret manager.
- Rotate any credential you suspect has been exposed and report it right away.
- Third-party model checkpoints and datasets must be license-checked before use.

## Visitors
Visitors sign in at reception, wear a badge, and are never left alone in the GPU lab.

## FAQ
**Can I use a personal phone for MFA?** Yes, for authenticator apps. Do not store company data on it.

**Can I upload a customer image to a public AI tool to debug?** No. Use the internal tooling.

**Who do I ask about a security exception?** Write to the CTO's office with a business justification; exceptions are time-limited.
