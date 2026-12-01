Classification: Internal

# Local Development Setup (Fleet Backend)

Owner: Sana Qureshi
Last updated: 2026-04-15

## Prerequisites
- A company MacBook with Docker Desktop (installed by Kandji)
- Access to the GitHub org `acme-robotics` (requested during onboarding)
- WireGuard VPN profile for internal resources
- `aws-vault` configured with your AWS profile
- Python 3.12 (managed with `pyenv` or `uv`)

## Quick start
```bash
git clone git@github.com:acme-robotics/fleet-core.git
cd fleet-core
make dev
```
`make dev` starts the **Docker Compose** stack: the FastAPI app with hot reload, PostgreSQL 16, Redis and a local Kafka-compatible broker. Seed data is loaded automatically.

Open http://localhost:8000/docs for the interactive API documentation.

## Secrets
- Fetch secrets using **`aws-vault`**, for example `aws-vault exec acme-dev -- make fetch-secrets`.
- Secrets are written to your local environment for the session and must not be stored elsewhere.
- **Never commit `.env` files.** The repository has a pre-commit hook and CI secret scanning that block this, but it is your responsibility too.
- If you accidentally commit a secret, rotate it right away and report it in `#security`.

## Common commands
| Command | Description |
|---|---|
| `make dev` | Start the local stack |
| `make test` | Run unit tests |
| `make lint` | Run ruff and mypy |
| `make migrate` | Apply database migrations |
| `make down` | Stop and remove containers |

## Working with data
Local PostgreSQL is separate from staging and production; use fixtures for tests. Do not copy production data to your laptop. Customer data is classified as Restricted; see data-classification.

## Troubleshooting
- Port already in use: stop other services on 5432, 6379 or 8000.
- Apple silicon image errors: ensure Docker Desktop uses the native architecture images.
- `aws-vault` prompts repeatedly: refresh your Okta session and check 2FA.
- Docker running out of disk: run `docker system prune` and `make down`.

## Next steps
Read branching-and-code-review for how to open a PR, and deployment-pipeline for how your change reaches production.

## FAQ
**Can I connect to staging from local?**
Yes, through the VPN and with proper credentials.

**Where do I ask for help?**
`#fleet-team` on Slack.
