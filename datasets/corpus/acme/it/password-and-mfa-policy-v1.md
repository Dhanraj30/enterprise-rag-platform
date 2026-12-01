Classification: Internal

# Password and MFA Policy

Owner: Arjun Mehta
Last updated: 2023-06-22
Effective: 2023-07-01

## Summary
This policy defines how Acme Robotics employees create and protect passwords and, optionally, second factors.

## Password requirements
- **Minimum length: 10 characters**, including at least one number and one symbol.
- Passwords must be **changed every 90 days**; Okta prompts users 7 days before expiry.
- Do not reuse your last five passwords.
- Do not write passwords on paper, in chat messages or in documents.
- Use of the company password manager is encouraged for all work credentials.

## Multi-factor authentication
- **MFA is optional** for most systems and is recommended for administrators and anyone with production access.
- Supported factors: Okta Verify push, authenticator apps, or SMS.
- Users who enable MFA keep the same 90-day password rotation.

## Service accounts and secrets
Service-account credentials and API keys must not be stored in code. Never commit `.env` files.

## Shared passwords
Do not email credentials to colleagues. Use the shared vault in the password manager.

## Enforcement
Okta enforces minimum length and the 90-day expiry. Accounts with expired passwords are locked until reset through the IT helpdesk.

## FAQ
**What happens when my password expires?**
Okta asks you to set a new one at next sign-in. If you are locked out, raise a ticket in the `IT` Jira project.

**Can I reuse an old password after a year?**
Yes, as long as it is not among your last five.

**Who do I tell about a suspected compromise?**
Arjun Mehta or the IT helpdesk.
