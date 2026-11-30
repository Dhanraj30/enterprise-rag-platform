Classification: Internal

# Backup and Restore Policy

Owner: Arjun Mehta
Last updated: 2026-01-09

## Scope
This document covers backups for Acme Fleet production data on AWS in `ap-south-1` (Mumbai) and describes how restore capabilities are verified.

## What is backed up
| System | Method | Retention |
|---|---|---|
| PostgreSQL 16 on RDS (fleet state) | **Automated daily snapshots** | **35 days** |
| Kafka (MSK) topics | Retention-based replay (not a backup) | Per topic configuration |
| Redis | Treated as cache; not backed up | n/a |
| Configuration and infrastructure code | GitHub repositories | Git history |
| Firmware build artifacts | S3 versioned bucket | 12 months |

RDS also provides point-in-time recovery within the retention window, subject to AWS limits.

## Retention
**RDS automated snapshots are taken daily and retained for 35 days.** Snapshots older than 35 days are deleted automatically. Long-term archival snapshots are created manually before major migrations and kept until the owning team signs off.

## Restore testing
A backup is only useful if it can be restored. The platform team runs a **quarterly restore test**:
1. Restore the latest snapshot into an isolated environment.
2. Run integrity checks and a sample of application queries.
3. Record the time taken (recovery time) and any problems.
4. File actions in Jira (`FLEET`) and share results in `#engineering`.

The quarterly test is scheduled outside the deploy-freeze window at the end of each quarter.

## Recovery objectives
The team aims for a recovery point of at most 24 hours (using snapshots) and a recovery time of a few hours for the Fleet database, with point-in-time recovery narrowing the loss window when it is available.

## Access
Restoring a production database requires an approved request via the access-request-process. Restored copies must be deleted after testing.

## Encryption
Snapshots are encrypted with AWS KMS keys managed by the platform team.

## Responsibilities
- Platform team: configure and monitor snapshots and restore tests.
- IT & Security: audit configuration each quarter.
- Application teams: tell the platform team about new data stores that need backups.

## FAQ
**Can I recover a table I dropped yesterday?**
Yes; raise a Sev2 or Sev3 ticket, and the on-call engineer restores from snapshot into a new instance.

**Are laptops backed up?**
No. Store work in approved systems.
