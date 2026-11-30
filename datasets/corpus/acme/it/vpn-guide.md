Classification: Internal

# VPN Guide (WireGuard)

Owner: Arjun Mehta
Last updated: 2025-12-12

## What it is
Acme Robotics uses **WireGuard** as its corporate VPN. It connects your laptop securely to internal services in our AWS `ap-south-1` environment and the office network.

## When you need it
The VPN is **required to reach any `*.acme-robotics.internal` hostname**, such as the internal dashboards, staging environments and `vpn.acme-robotics.internal` itself. Public services (Slack, GitHub, Okta, email) do not require the VPN.

## Split tunnel
The VPN uses **split tunnelling**: only traffic destined for Acme internal networks goes through the tunnel; the rest of your internet traffic goes directly. This keeps video calls and downloads fast. If you are on public Wi-Fi and want extra protection for all traffic, ask IT about the optional full-tunnel profile.

## Getting set up
1. Sign in to Okta with 2FA.
2. Open the **WireGuard app tile** in Okta and download your personal configuration.
3. Install the WireGuard app for macOS (pre-installed on managed laptops).
4. Import the configuration file and activate the tunnel.
5. Visit an internal URL (for example the staging status page) to verify.

The configuration is tied to your identity; **do not share it** with others. If you think your config has been exposed, download a new one from the Okta tile and report it on `#security`.

## Troubleshooting
| Symptom | What to try |
|---|---|
| Tunnel connects but internal sites do not load | Check your DNS setting is applied; toggle the tunnel off and on |
| Handshake fails | Verify your clock is correct and that outbound UDP is not blocked by your network |
| Slow connection | Make sure you are on the split-tunnel profile |
| Config download unavailable | Confirm you completed 2FA and that your Okta account is active |

## Best practice
- Turn on the VPN before connecting to staging or running `aws-vault` commands that reach internal endpoints.
- Disconnect when working only on public services.
- Keep the laptop updated via Kandji so the WireGuard client stays current.

## Access to production
The VPN alone does not give production access; that needs a separate request through the access-request-process.

## FAQ
**Can I use the VPN on my phone?**
Only if approved for mobile device management; ask IT.

**Why do I need a new config after a device change?**
Each device gets its own keys.

**Who owns the VPN?**
The IT & Security team under Arjun Mehta.
