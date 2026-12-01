Classification: Internal

# IT Onboarding Checklist

Owner: Arjun Mehta
Last updated: 2026-02-18

## Overview
This checklist covers what IT sets up for every new joiner at Acme Robotics, and what new joiners and their managers need to do. It aims to make the first day productive and secure.

## Before day 1 (manager)
- Raise the onboarding ticket in Jira using the **`IT-ONBOARD`** request type at least 5 working days before the start date.
- State the role, team, location (Pune, Bengaluru or remote), and any special access (for example GitHub teams or Jira projects).
- For remote joiners, confirm the shipping address so the laptop arrives before day 1.

## Equipment
| Role | Laptop issued on day 1 |
|---|---|
| Engineers | **MacBook Pro 14"** |
| All other roles | **MacBook Air** |

Laptops are enrolled in Kandji MDM before handover, with FileVault turned on. Accessories (monitor, keyboard, headset) are available on request from the IT desk.

## Accounts
1. **Okta account** created via the `IT-ONBOARD` ticket; login details are shared on day 1.
2. **2FA is mandatory and must be set up within 48 hours** of account creation. Accounts without 2FA are suspended until it is configured.
3. Install 1Password and sign in to the company vault; see password-and-mfa-policy-v2.
4. Slack, Google Workspace/Outlook mail and the HR portal are provisioned through Okta.
5. Engineers are added to the GitHub org `acme-robotics` and the relevant Jira projects (`FLEET`, `FW`, `IT`).

## Day-1 tasks for the new joiner
- [ ] Collect or receive laptop and sign the asset form
- [ ] Log in to Okta and complete 2FA enrolment
- [ ] Install the VPN profile from the Okta app tile (see vpn-guide)
- [ ] Complete the security awareness module (30 minutes)
- [ ] Join `#security` and `#it-help` on Slack
- [ ] Read the code of conduct and data-classification policy

## First week
Engineers should complete the local dev setup guide. All joiners meet the buddy assigned by their manager and attend the company orientation held every Monday.

## Offboarding note
The same ticketing flow is used when someone leaves; accounts are disabled at the end of the last working day.

## FAQ
**My 2FA device was lost on day 2. What now?**
Contact IT on `#it-help`; identity verification is done by your manager over video.

**Can I use my personal laptop?**
No. Company data should only be accessed from managed devices.

**How long does access to GitHub take?**
Usually same day, once your Okta account is active.

**Who do I ask about equipment problems?**
IT desk via Slack `#it-help` or an `IT` Jira ticket.
