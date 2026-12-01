Classification: Internal

# Branching and Code Review

Owner: Sana Qureshi
Last updated: 2026-02-24

## Branching model
Acme Robotics engineering uses **trunk-based development** in the GitHub organisation `acme-robotics`.
- `main` is the trunk and **must always be deployable**.
- Work happens on **short-lived branches**, ideally merged within one or two days. Long-running feature branches are discouraged; use feature flags to hide unfinished work.
- Branch names: `<jira-key>-short-description`, for example `FLEET-1234-zone-routing`.
- **Squash merge** is the default merge method, so each pull request becomes a single commit on `main` with a clear message.

## Pull requests
- Keep PRs small (ideally under 400 changed lines) and focused on one purpose.
- Link the Jira ticket (`FLEET`, `FW` or `IT`) in the description.
- CI (GitHub Actions) must be green: lint, unit tests, type-checks and security scanning.
- Add screenshots or logs for behaviour changes.
- Mark drafts as drafts; request review only when CI passes.

## Review requirements
| Repository area | Required approvals |
|---|---|
| Most repositories | **At least 1** |
| **`fleet-core`** and anything under **`infra/`** | **2** |

Reviews are expected **within 1 business day**. If you cannot review in time, tell the author on Slack so they can ask someone else. Authors should not merge their own PR without the required approvals, even for small changes.

## What reviewers look for
1. Correctness and edge cases
2. Tests that exercise new behaviour
3. Readability and naming
4. Security (input validation, secrets, permissions)
5. Operational impact: logging, metrics, migrations and rollbacks
6. Compatibility with the API and telemetry schemas

Use comments labelled `nit:` for optional style points, so authors can distinguish them from blocking issues.

## Hotfixes
Hotfixes follow the same path, but the review may be done synchronously over a call with the on-call engineer. Postmortem actions should note any shortcuts taken.

## Release and deploy
Merging to `main` triggers deployment for the Fleet backend; see deployment-pipeline. Firmware follows its own release flow described in firmware-release-process.

## FAQ
**Can I commit directly to `main`?**
No. Branch protection requires a PR.

**What if reviewers disagree?**
The code owner decides; escalate to the Engineering Manager if needed.

**How do I update my branch?**
Rebase onto `main` and force-push to your own branch.
