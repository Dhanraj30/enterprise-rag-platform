Classification: Internal

# Engineering Stack Overview

Owner: Lucía Fernández
Last updated: 2026-01-28

## Introduction

This document describes the technology behind Orbit Classroom, our learning management system for high schools. It is written for new engineers and for anyone who needs to understand how the pieces fit together. Orbit is a small team, so we favour managed services and a small number of well-known tools over bespoke infrastructure.

## Summary

| Layer | Technology |
|---|---|
| Language | TypeScript |
| Runtime | Node 22 |
| Backend framework | NestJS |
| Database | PostgreSQL on Supabase |
| Web hosting | Vercel |
| Billing | Stripe |
| Feature flags | LaunchDarkly |
| Alerting | Opsgenie |
| Region | ca-central-1 (Canada) |

## Application

The codebase is TypeScript throughout. The backend API is built with NestJS on Node 22 and is organised into modules: accounts, classes, assignments, grading, messaging and billing. The web frontend is a single-page application built from the same TypeScript types, and it is deployed on Vercel.

We use a monorepo layout so the API, the web app and shared libraries can evolve together. Shared types for the API contracts live in a common package.

## Data

Application data is stored in PostgreSQL hosted by Supabase in the Canadian region. We use Supabase for the managed database, backups and authentication primitives. Key conventions:

- Migrations are versioned in the repository and applied in CI.
- Every table that holds school data has a `school_id` column, and Postgres row-level security enforces access.
- Point-in-time recovery is enabled on production.
- Analytics queries run against a read replica rather than the primary.

## Billing

Stripe handles subscription billing and invoicing. Plans are priced per student per year; see the Pricing document for current numbers. Webhooks from Stripe are processed by a dedicated NestJS module that is idempotent and logs every event.

## Feature flags

LaunchDarkly controls rollout of new features, per-school betas and kill switches. Every new user-facing feature should ship behind a flag and be removed from the code when the rollout is complete.

## Observability

Logs and metrics are shipped to our monitoring provider. Alerts route to Opsgenie, which pages the on-call engineer for Sev1 incidents. See the Incident Response runbook.

## Environments

- **Local:** Docker-based Postgres plus seeded test data.
- **Preview:** one environment per pull request, created by Vercel.
- **Production:** deployed on merge to the main branch.

See the Deploy Process document for the full pipeline.

## Conventions

- Use ESLint and Prettier, enforced in CI.
- Strict TypeScript mode is required; avoid `any`.
- Write unit tests for services and end-to-end tests for critical flows such as assignment submission.
- Document architectural decisions as short ADRs in the engineering wiki.

## FAQ

**Why Supabase instead of self-hosting?** It reduces operational load for a small team and has a Canadian region.

**Where do I ask about the stack?** Lucía Fernández or the `#engineering` channel.
