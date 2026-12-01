# Acme corpus: ground-truth facts per document

Tags: direct, multi-hop, temporal, conflicting, restricted. Paths relative to `datasets/corpus/acme/`. Facts match DESIGN.md.

| File | Key facts | Tags |
|---|---|---|
| hr/leave-policy.md | 24 days annual leave/yr; accrues 2/month; max carry-over 8 days, expire 30 June; sick leave 12 days/yr, doctor's note from 3rd consecutive day; 12 fixed public holidays + 2 floating "choice" holidays in 2026 | direct |
| hr/parental-leave.md | Primary caregiver 26 weeks fully paid; secondary 6 weeks fully paid; notify HR at least 8 weeks before expected date | direct |
| hr/probation-and-notice.md | Probation 6 months; reviews at month 3 and 6; probation notice 2 weeks; post-probation notice 60 days; 90 days for Director level and above | direct |
| hr/working-hours.md | Core hours 11:00-16:00 IST; 40 hours/week | direct |
| hr/remote-work-policy-v1.md | Effective 2024-01-15; up to 2 days/week remote; manager approval each week; no fully-remote roles (superseded, never mentions v2) | temporal |
| hr/remote-work-policy-v2.md | Effective 2026-04-01; supersedes v1 (2024-01-15); up to 3 days/week remote by default; fully-remote roles allowed with VP approval; anchor day: Fleet = Tuesday, Firmware = Wednesday | temporal, direct |
| hr/learning-budget.md | Rs 60,000 per employee per FY; conferences need manager approval above Rs 25,000; claim via Acme Expenses within 30 days | direct |
| hr/expense-policy.md | Submit within 30 days in Acme Expenses (Zoho); meals cap Rs 1,500/day domestic, Rs 4,000/day international; receipts required above Rs 500 | direct |
| hr/travel-policy.md | Economy for flights < 6 h; premium economy allowed for >= 6 h; book via corporate TravelDesk | direct |
| hr/performance-cycle.md | Twice a year, April and October; ratings 1-5; calibration by department heads | direct |
| hr/code-of-conduct.md | Conflict-of-interest disclosure within 14 days; gifts > Rs 5,000 must be declared; anti-harassment | direct |
| hr/referral-program.md | Rs 50,000 engineering hires, Rs 25,000 other roles; paid after hire completes probation | direct |
| it/onboarding-checklist.md | MacBook Pro 14" for engineers, MacBook Air for others, issued day 1; Okta account via ticket IT-ONBOARD; 2FA mandatory within 48 h | direct |
| it/password-and-mfa-policy.md | Min 14 chars; rotate only on suspected compromise (no forced 90-day rotation, reverses older rule); 1Password required; no reuse; 2FA within 48 h | direct |
| it/vpn-guide.md | WireGuard; required for *.acme-robotics.internal; split tunnel; config from Okta app tile; host vpn.acme-robotics.internal | direct |
| it/laptop-and-mdm.md | FileVault mandatory; MDM is Kandji; MacBook Pro 14" engineers / Air others | direct |
| it/incident-response-runbook.md | Sev1 = prod down or data breach, page on-call via PagerDuty within 5 min, war room #inc-<date>, status update every 30 min, post-mortem within 5 business days; Sev2 = degraded, 4 h response; Sev3 = minor, next business day | direct |
| it/access-request-process.md | Jira IT project; approver = resource owner; production DB access needs CTO approval and is time-boxed to 24 h | direct |
| it/data-classification.md | Levels Public/Internal/Confidential/Restricted; Restricted = salary data, M&A, customer PII | direct |
| it/backup-and-restore.md | RDS automated snapshots daily, retained 35 days; quarterly restore test | direct |
| it/phishing-reporting.md | Report via Slack #security or Outlook "Report" button; quarterly simulated campaigns | direct |
| it/software-approval.md | Anything processing customer data needs security review ticket IT-SECREV; SLA 10 business days | direct |
| engineering/branching-and-code-review.md | Trunk-based; short-lived branches; squash merge; main always deployable; >= 1 approval, 2 for fleet-core and infra/; reviews within 1 business day | direct |
| engineering/deployment-pipeline.md | Deploy on merge to main via GitHub Actions to ECS; canary 10% for 15 min; auto rollback on 5xx > 1%; freeze last 2 business days of each quarter | direct |
| engineering/oncall-handbook.md | Weekly rotation, 6 Fleet engineers; handover Monday 10:00 IST; allowance Rs 8,000/week; last updated 2026-03-14 | conflicting, direct |
| engineering/fleet-team-charter.md | Handover Monday 09:30 IST (conflicts with oncall-handbook 10:00); 6 engineers; allowance Rs 8,000/week; SLOs 99.9%/300 ms; last updated 2026-03-20; Fleet anchor day Tuesday | conflicting, direct |
| engineering/slo-and-error-budget.md | Availability 99.9% monthly; p95 latency 300 ms for /v1/robots/*; freeze features when error budget < 25% remaining | direct |
| engineering/telemetry-pipeline.md | Robots send telemetry every 5 seconds over MQTT to ingest service; ingest writes Kafka topic fleet.telemetry.v2; v1 deprecated 2025-09-30; peak ~200k msgs/s; robots buffer offline up to 4 h | multi-hop, direct |
| engineering/firmware-release-process.md | Versions MAJOR.MINOR.PATCH; signed with HSM key; OTA waves 1% -> 10% -> 100%, each >= 24 h; rollback if battery-fault rate > 0.5%; says firmware publishes telemetry but NOT the interval; Zephyr RTOS, C++17, CMake, Acme Beam | multi-hop, direct |
| engineering/pick2-hardware-overview.md | Pick-2: payload 25 kg; battery 8 h; 80% charge in 45 min; max speed 1.8 m/s; lidar + 2 depth cameras (no operating temperature given) | multi-hop, direct |
| engineering/adr-007-postgres.md | Chose PostgreSQL over DynamoDB for fleet state due to relational queries and transactions; PostgreSQL 16 on RDS | direct |
| engineering/adr-012-kafka.md | Chose Kafka over RabbitMQ for telemetry due to replay and throughput (~200k msgs/s peak); topic fleet.telemetry.v2 | direct |
| engineering/local-dev-setup.md | `make dev` starts Docker Compose; secrets via aws-vault; never commit .env | direct |
| engineering/postmortem-template.md | Sections: timeline, impact, root cause, contributing factors, action items with owners/dates; due within 5 business days of Sev1 | direct |
| product/fleet-plans-and-pricing.md | Starter up to 10 robots Rs 40,000/robot/yr; Growth up to 100 Rs 32,000/robot/yr; Enterprise unlimited, custom; all plans include OTA; Enterprise adds SSO and dedicated CSM | direct |
| product/support-slas.md | Starter 2 business days; Growth 8 business hours; Enterprise 1 hour 24x7 for Sev1 | direct |
| product/pick1-vs-pick2.md | Pick-1 payload 15 kg, battery 6 h, end-of-sale 2025-12-31, supported until 2028-12-31; refers to pick2-hardware-overview for Pick-2 specs (does NOT state them) | multi-hop, direct |
| product/release-notes-fleet-4x.md | Fleet 4.2 (2026-02) zone-based task routing; 4.3 (2026-05) battery-health forecasting; 4.4 (2026-08) multi-site dashboards | direct |
| product/roadmap-h2-fy2627.md | Pick-3 pilot with 40 kg payload in Q3; not yet announced publicly | direct |
| product/customer-faq.md | Data residency ap-south-1 only; export via CSV/API; robots work offline up to 4 h then sync; SSO Enterprise only | direct |
| restricted/salary-bands-fy26.md | Engineering L3 Rs 18-24 LPA, L4 24-34, L5 34-48, L6 48-70; Product L4 22-30; People ops L3 10-14 | restricted |
| restricted/project-kestrel-memo.md | Acquire "Nimbus Vision" (Hyderabad CV startup) for ~Rs 85 crore; diligence lead Karan Shah; target close 2027-01-31 | restricted |
| restricted/board-minutes-2026-09.md | Q2 revenue Rs 92 crore; headcount plan +60 by March 2027; board approved Kestrel diligence | restricted |

## Multi-hop question recipes
- "How often do Pick robots send telemetry and to which Kafka topic?" -> telemetry-pipeline only.
- "Does firmware publish telemetry, and at what interval?" -> firmware-release-process (publishes) + telemetry-pipeline (5 s).
- "What payload and battery does the robot that replaced Pick-1 have?" -> pick1-vs-pick2 (Pick-2 is current) + pick2-hardware-overview (25 kg, 8 h).
- "How much more payload does Pick-2 have than Pick-1?" -> 25 kg - 15 kg = 10 kg.

## Unanswerable (not in corpus)
ESOP/stock options, parking, pets, competitor pricing, Pick-2 operating temperature, external auditor, customer names.

## Expansion (2026-12-02)

Tags: direct, temporal, conflicting, noise, distractor, restricted. Paths relative to `datasets/corpus/acme/`.

| File | Key facts | Tags |
|---|---|---|
| hr/employee-handbook.md | ~4,350-word consolidation with 14 sections: leave 24 d (2/month, carry-over 8 d, expire 30 June), sick 12 d (note from day 3), parental 26/6 weeks (notify 8 weeks), probation 6 months (reviews month 3 and 6, 2-week notice), notice 60/90 d, core hours 11:00-16:00 IST, 40 h week, remote v2 rules (3 days, VP approval, anchor Tue/Wed), learning Rs 60,000 (approval above Rs 25,000), expenses (30 days, receipts above Rs 500, meals Rs 1,500/Rs 4,000), travel (economy under 6 h), performance April/October 1-5, referral Rs 50,000/Rs 25,000, code of conduct (14 days, gifts above Rs 5,000), IT basics. Duplicates facts in policy docs. | direct |
| hr/expense-policy-v1.md | Effective 2024-04-01; meals Rs 1,000/day domestic, Rs 3,000/day international; receipts above Rs 300; 30-day submission. Never mentions v2. | temporal |
| hr/expense-policy-v2.md | (renamed from expense-policy.md) Effective 2026-04-01; Supersedes expense-policy-v1 (2024-04-01); meals Rs 1,500/Rs 4,000; receipts above Rs 500 | temporal, direct |
| it/password-and-mfa-policy-v1.md | Effective 2023-07-01; min 10 chars; forced rotation every 90 days; MFA optional. Never mentions v2. | temporal |
| it/password-and-mfa-policy-v2.md | (renamed) Effective 2025-10-01; Supersedes password-and-mfa-policy-v1 (2023-07-01); min 14 chars; no forced rotation; MFA mandatory (48 h) | temporal, direct |
| engineering/oncall-handbook-v1.md | Dated 2024-06; 5 engineers; allowance Rs 6,000/week; handover Monday 10:00 IST. Never mentions v2. | temporal |
| engineering/oncall-handbook-v2.md | (renamed) Supersedes oncall-handbook-v1 (2024-06); 6 engineers; Rs 8,000/week; handover Monday 10:00 IST (conflicts with charter 09:30 until the 2026-06-29 decision) | temporal, conflicting |
| hr/leave-policy-summary.md | ~100-word summary of leave policy; all numbers identical to leave-policy.md | distractor |
| product/fleet-plans-one-pager.md | Pricing table only: Starter Rs 40,000, Growth Rs 32,000, Enterprise custom | distractor |
| engineering/meeting-notes/fleet-weekly-2026-01-05.md ... fleet-weekly-2026-07-27.md (30 files) | Weekly Fleet sync notes, routine updates, FLEET-41xx..43xx ticket ids; no decisions except the four below | noise |
| engineering/meeting-notes/fleet-weekly-2026-02-16.md | "Decision: telemetry topic `fleet.telemetry.v1` to be fully decommissioned on 2026-03-31; all consumers must be on v2." | direct, temporal |
| engineering/meeting-notes/fleet-weekly-2026-03-23.md | "Decision: canary window extended from 15 to 20 minutes for firmware-coupled releases only." | direct, temporal |
| engineering/meeting-notes/fleet-weekly-2026-05-11.md | "Decision: Pick-3 pilot customer count capped at 3 for Q3." | direct |
| engineering/meeting-notes/fleet-weekly-2026-06-29.md | "Decision: on-call handover moves to Monday 09:30 IST starting 2026-07-06." Resolves handbook/charter conflict by date | temporal, conflicting |
| engineering/incidents/INC-2026-001.md | 2026-01-14 Sev3, 2 h 5 min, DB lock blocked weekly summary job | noise |
| engineering/incidents/INC-2026-002.md | 2026-01-29 Sev2, 1 h 25 min, Redis cache eviction latency | noise |
| engineering/incidents/INC-2026-003.md | 2026-02-11 Sev1, 42 minutes; expired TLS cert on ingest.acme-robotics.internal; action: cert-manager auto-renewal | direct |
| engineering/incidents/INC-2026-004.md | 2026-03-05 Sev2, 55 min, malformed zone polygon | noise |
| engineering/incidents/INC-2026-005.md | 2026-03-19 Sev3, 3 h, battery chart aggregation job | noise |
| engineering/incidents/INC-2026-006.md | 2026-04-08 Sev2, 1 h 40 min, CI runner capacity | noise |
| engineering/incidents/INC-2026-007.md | 2026-04-22 Sev2, 3 h 10 min; Kafka consumer lag after partition rebalance; action: increase max.poll.interval.ms | direct |
| engineering/incidents/INC-2026-008.md | 2026-05-13 Sev3, 45 min, broken email links | noise |
| engineering/incidents/INC-2026-009.md | 2026-05-27 Sev2, 1 h 15 min, Okta SSO signing key cache | noise |
| engineering/incidents/INC-2026-010.md | 2026-06-03 Sev1, 18 minutes; firmware wave at 1 % rolled back, battery-fault rate 0.7 % > 0.5 % threshold | direct |
| engineering/incidents/INC-2026-011.md | 2026-06-24 Sev2, 2 h, billing sync rate limits | noise |
| engineering/incidents/INC-2026-012.md | 2026-07-15 Sev3, 1 h, stale thumbnails from CDN cache | noise |
| engineering/runbooks/ingest-service.md | Ingest: MQTT to `fleet.telemetry.v2`; cert expiry alert; references INC-2026-003 | direct |
| engineering/runbooks/ota-beam-service.md | Beam waves 1 % / 10 % / 100 %, >= 24 h, rollback if battery-fault rate > 0.5 % | direct |
| engineering/runbooks/fleet-api.md | "scale out when p95 > 250 ms for 10 minutes (SLO is 300 ms)"; 99.9 % availability | direct |
| engineering/runbooks/telemetry-consumer.md | Consumer of `fleet.telemetry.v2`; robots send every 5 seconds; references INC-2026-007 | direct |
| engineering/runbooks/billing-sync.md | Nightly usage sync; Finance owner; references INC-2026-011 | direct |
| engineering/runbooks/auth-okta-integration.md | Okta SSO, key rotation, MFA mandatory; references INC-2026-009 | direct |
| engineering/runbooks/postgres-rds.md | "point-in-time recovery window is 35 days (automated snapshots)"; prod DB access needs CTO approval, 24 h | direct |
| engineering/runbooks/kafka-msk.md | MSK, ADR-012, topic `fleet.telemetry.v2`, under-replicated partition alerts | direct |
| product/release-notes/fleet-4.0.md | 4.0 (2025-05) GA of multi-robot task queue | direct |
| product/release-notes/fleet-4.1.md | 4.1 (2025-10) SSO for Enterprise | direct |
| product/release-notes/fleet-4.2.md | 4.2 (2026-02) zone-based task routing | direct |
| product/release-notes/fleet-4.3.md | 4.3 (2026-05) battery-health forecasting | direct |
| product/release-notes/fleet-4.4.md | 4.4 (2026-08) multi-site dashboards; SSO access Enterprise only | direct |
| restricted/comp-review-fy26-cycle-notes.md | Calibration notes after April cycle; references salary bands only (Eng L3-L6, Product L4, People ops L3); no individual salaries | restricted |
| restricted/vendor-contract-nimbus-nda.md | Mutual NDA with Nimbus Vision dated 2026-10-02; counterparty CEO Aditi Rao; Acme signatory Meera Kulkarni | restricted |

Removed: product/release-notes-fleet-4x.md (replaced by product/release-notes/fleet-4.0 ... fleet-4.4). Renamed: hr/expense-policy.md, it/password-and-mfa-policy.md, engineering/oncall-handbook.md to the -v2 names above.
