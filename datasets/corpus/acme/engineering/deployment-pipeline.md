Classification: Internal

# Deployment Pipeline (Fleet Backend)

Owner: Sana Qureshi
Last updated: 2026-03-08

## Overview
The Acme Fleet backend (Python 3.12 / FastAPI) is deployed continuously. Every merge to `main` flows through GitHub Actions to Amazon ECS Fargate in `ap-south-1`.

## Pipeline stages
1. **Merge to `main`** (squash merge after review).
2. **Build and test**: GitHub Actions runs linting, unit and integration tests, and builds a container image tagged with the commit SHA.
3. **Push** the image to the container registry (ECR).
4. **Database migrations** run as a pre-deploy task; they must be backwards compatible with the previous release.
5. **Canary release**: the new version receives **10% of traffic for 15 minutes** while the previous version serves the rest.
6. **Automatic rollback**: if the **5xx error rate exceeds 1%** during the canary, the deployment is rolled back automatically.
7. **Full rollout** to 100% if the canary passes.
8. A Slack notification is posted in `#deploys` with the result.

## Deploy freeze
There is a **deploy freeze during the last 2 business days of each quarter**. Only incident fixes approved by the Engineering Manager or CTO can ship in that window. The freeze gives finance and operations stable systems at quarter-end.

## Monitoring during a deploy
Watch the deploy dashboard for request rate, latency, 5xx rate and database connections. The author of the merged change is responsible for the first 30 minutes after rollout and should stay online.

## Rollbacks
- Automatic rollback applies to canary failures.
- For problems found later, re-deploy the previous image from the ECS console or run the "rollback" workflow in GitHub Actions.
- Database migrations should be expand-and-contract so rollbacks of application code do not break the schema.

## Configuration and secrets
Application configuration is stored in AWS Parameter Store and Secrets Manager, never in the repository. Developers use `aws-vault` locally.

## Environments
| Environment | Trigger | Purpose |
|---|---|---|
| dev | every PR (preview) | developer testing |
| staging | merge to `main` | integration checks |
| production | after staging success | customers |

## FAQ
**Can I skip the canary?**
No, except for incident mitigations approved by the incident commander.

**What does a failed canary create?**
A Slack alert and a Jira ticket in `FLEET` for follow-up.

**Does this apply to firmware?**
No. Firmware ships via the OTA process in firmware-release-process.

**Who owns the pipeline?**
The Fleet platform team under Sana Qureshi.
