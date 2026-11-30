Classification: Internal

# Deploy Process

Owner: Lucía Fernández
Last updated: 2026-07-08

## Principles

At Orbit we ship small changes often. Deploys are boring, automated and reversible. Production is protected by review, tests and feature flags rather than by long release meetings.

## Pipeline

1. **Branch and pull request.** Create a short-lived branch and open a pull request against `main`.
2. **Preview deployment.** Vercel creates a **preview deployment for every pull request** and posts the URL on the PR. Reviewers use it to check the change in a real browser. Preview environments use seeded test data, never production data.
3. **Checks.** CI runs lint, type checks, unit tests and end-to-end tests. All must pass.
4. **Review.** At least one approving review from another engineer is required.
5. **Merge.** Merging to `main` triggers an automatic **production deploy** on Vercel. There is no separate manual release step.
6. **Verify.** The author watches error rates and key dashboards for at least 15 minutes after the deploy.

## Feature flags

We use LaunchDarkly for anything user-visible or risky.

- New features ship dark (flag off) and are enabled gradually: internal users, a pilot school, then everyone.
- Flags have an owner and a removal date. Stale flags are reviewed monthly.
- A flag can serve as a kill switch during an incident, which is usually faster than a rollback.

## Database migrations

- Migrations must be backward compatible with the previous version of the application, since both versions run briefly during a deploy.
- Destructive changes (dropping a column) happen in a later deploy after the code stops using it.
- Migrations run in CI against a copy of the schema before merge.

## Rollback

If a deploy causes a problem:

- Turn off the relevant LaunchDarkly flag if there is one.
- Otherwise, use Vercel's instant rollback to promote the previous production deployment.
- Open an incident following the Incident Response runbook if users are affected.

## Timing guidelines

| Situation | Guidance |
|---|---|
| Normal change | Merge any time during working hours |
| Large or risky change | Merge early in the week, with a flag |
| Back-to-school weeks | Extra caution; avoid unflagged changes in late August and early September |
| Friday evening | Avoid unless fixing a Sev1 |

## Hotfixes

Hotfixes follow the same pipeline, but review can be done by the on-call engineer after merge for Sev1 incidents. Record the change in the incident notes.

## FAQ

**Do I need approval to deploy?** No. Merging an approved PR deploys it.

**How long does a deploy take?** Usually a few minutes after merge.

**Who owns the pipeline?** Lucía Fernández, CTO, and the engineering team.
