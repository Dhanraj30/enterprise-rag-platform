Classification: Internal

# Password and MFA Policy

Owner: Arjun Mehta
Last updated: 2026-01-28
Effective: 2025-10-01
Supersedes password-and-mfa-policy-v1 (2023-07-01)

## Summary
This policy defines how Acme Robotics employees create, store and protect passwords and second factors. It is based on current security guidance that favours long, unique passwords over frequent forced changes.

## Password requirements
- **Minimum length: 14 characters.**
- **No password reuse** across systems, or between work and personal accounts.
- Passwords must be generated and stored in **1Password**; use it for every work credential.
- Do not write passwords on paper, in chat messages or in documents.

## Rotation
**Passwords are rotated only on suspected compromise.** There is **no forced 90-day rotation**. This explicitly reverses the older rule that required a change every 90 days; research shows forced rotation leads to weaker, predictable passwords. If you see references to 90-day expiry in old Confluence pages, they are outdated and this policy prevails.

Rotate immediately if:
- you entered a password into a suspicious site,
- a service you use has announced a breach, or
- you suspect a device was lost or compromised.

Report such cases on `#security`.

## Multi-factor authentication
- 2FA is mandatory on Okta, and new accounts must enable it **within 48 hours**.
- Preferred factors: Okta Verify push or a hardware security key. SMS is allowed only as a fallback.
- Production systems, GitHub, AWS consoles and 1Password require MFA in every case.
- Keep recovery codes in 1Password, not on your laptop's desktop.

## Service accounts and secrets
Service-account credentials and API keys are not stored in code. Developers use `aws-vault` for AWS access and the secrets store for application configuration. Never commit `.env` files.

## Shared passwords
Use shared vaults in 1Password; do not email credentials to colleagues.

## Enforcement
Okta enforces minimum length. Quarterly reports flag accounts without MFA, and these are disabled after a reminder.

## FAQ
**Why did Acme stop 90-day rotation?**
Forced rotation encourages small variations of the same password. Length and uniqueness protect better.

**Can I use a passphrase?**
Yes; a passphrase of 14 or more characters meets the policy.

**What if 1Password asks me to change a weak password?**
Do so; weak or reused passwords flagged by 1Password should be replaced.

**Who do I tell about a suspected compromise?**
`#security` on Slack, or Arjun Mehta directly.
