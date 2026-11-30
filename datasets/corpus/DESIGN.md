# Corpus design — ground truth for the demo tenants

This file is the **single source of truth** for every fact in the synthetic corpus. Documents are generated from it;
the golden Q&A set (Milestone 5) is derived from it. If a document and this file disagree, the document is wrong.

All companies, people, numbers and policies are fictional.

---

## Tenant A — Acme Robotics Pvt. Ltd. (`acme`)

Mid-size company (~420 employees), Pune HQ + Bengaluru office + remote staff. Builds warehouse picking robots
("Acme Pick-1", "Acme Pick-2") and the fleet-management SaaS "Acme Fleet". Fiscal year April–March.

### People (used across docs; consistent everywhere)
| Name | Role |
|---|---|
| Meera Kulkarni | CEO |
| Rohan Deshpande | CTO |
| Priya Nair | Head of People (HR) |
| Arjun Mehta | Head of IT & Security |
| Sana Qureshi | Engineering Manager, Fleet platform |
| Vikram Iyer | Staff Engineer, Robotics firmware |
| Neha Bhatt | Product Manager, Acme Fleet |
| Karan Shah | Finance Controller |

### Systems
- Source control: GitHub org `acme-robotics`. CI: GitHub Actions. Cloud: AWS `ap-south-1` (Mumbai).
- Chat: Slack. Tickets: Jira (`FLEET`, `FW`, `IT` projects). Docs: Confluence (being migrated to this platform).
- Identity: Okta SSO. VPN: WireGuard (`vpn.acme-robotics.internal`). Password manager: 1Password.
- Fleet backend: Python 3.12 / FastAPI, PostgreSQL 16 on RDS, Redis, Kafka (MSK), deployed on ECS Fargate.
- Firmware: C++17, Zephyr RTOS, built with CMake; OTA updates via "Acme Beam" service.

### HR facts (hr/)
- **Annual leave**: 24 days/year, accrued 2/month, max carry-over 8 days into next FY (expire 30 June).
- **Sick leave**: 12 days/year, doctor's note required from the 3rd consecutive day.
- **Parental leave**: primary caregiver 26 weeks fully paid; secondary caregiver 6 weeks fully paid. Must notify
  HR ≥ 8 weeks before expected date.
- **Probation**: 6 months; review at month 3 and month 6; notice period during probation 2 weeks.
- **Notice period** (post-probation): 60 days for all roles; 90 days for Director level and above.
- **Working hours**: core hours 11:00–16:00 IST; 40 hours/week.
- **Remote work — TEMPORAL PAIR** (both docs exist; v2 must win):
  - `remote-work-policy-v1.md` (effective 2024-01-15): up to **2 days/week** remote; manager approval each week;
    no fully-remote roles.
  - `remote-work-policy-v2.md` (effective 2026-04-01, supersedes v1): up to **3 days/week** remote by default;
    fully-remote roles allowed with VP approval; one "anchor day" per team (Fleet team: Tuesday; Firmware: Wednesday).
- **Learning budget**: ₹60,000 per employee per FY; conferences need manager approval above ₹25,000.
- **Expense reimbursement**: submit within 30 days in "Acme Expenses" (Zoho); meals cap ₹1,500/day domestic,
  ₹4,000/day international; receipts required above ₹500.
- **Travel**: economy for flights < 6 h; premium economy allowed ≥ 6 h; book via corporate TravelDesk.
- **Performance cycle**: twice a year, April and October; ratings 1–5; calibration by department heads.
- **Holidays 2026**: 12 fixed public holidays + 2 floating "choice" holidays.
- **Code of conduct**: anti-harassment, conflict-of-interest disclosure within 14 days, gifts > ₹5,000 must be declared.
- **Referral bonus**: ₹50,000 for engineering hires, ₹25,000 other roles, paid after the hire completes probation.

### IT & Security facts (it/)
- **Onboarding**: laptop (MacBook Pro 14" for engineers, MacBook Air for others) issued day 1; Okta account created
  by IT ticket `IT-ONBOARD`; 2FA mandatory within 48 h.
- **Password policy**: min 14 chars, rotated only on suspected compromise (no forced 90-day rotation — this
  explicitly reverses an older rule), 1Password required, no password reuse.
- **VPN**: WireGuard; required for `*.acme-robotics.internal`; split tunnel; config from Okta app tile.
- **Laptop encryption**: FileVault mandatory; MDM is Kandji.
- **Incident response**: Sev1 = production down or data breach → page on-call via PagerDuty within 5 min, war room
  `#inc-<date>`, status update every 30 min, post-mortem within 5 business days. Sev2 = degraded, 4 h response.
  Sev3 = minor, next business day.
- **Access requests**: Jira `IT` project, approver = resource owner; production DB access needs CTO approval and
  is time-boxed to 24 h.
- **Data classification**: Public / Internal / Confidential / Restricted. Restricted = salary data, M&A, customer PII.
- **Backups**: RDS automated snapshots daily, retained 35 days; quarterly restore test.
- **Phishing**: report via Slack `#security` or the Outlook "Report" button; quarterly simulated campaigns.
- **Software approval**: anything processing customer data needs a security review ticket (`IT-SECREV`); SLA 10
  business days.

### Engineering facts (engineering/)
- **Branching**: trunk-based; short-lived branches; squash merge; `main` always deployable.
- **Code review**: ≥ 1 approval; 2 for `fleet-core` and anything under `infra/`. Reviews within 1 business day.
- **Deploys**: Fleet backend deploys on merge to `main` via GitHub Actions → ECS; canary 10% for 15 min; auto
  rollback on 5xx > 1%. Deploy freeze: last 2 business days of each quarter.
- **On-call**: weekly rotation, Fleet team 6 engineers; handover Monday 10:00 IST; on-call allowance ₹8,000/week.
- **SLOs (Acme Fleet API)**: availability 99.9 % monthly; p95 latency 300 ms for `/v1/robots/*`; error budget policy:
  freeze features when budget < 25 % remaining.
- **Robot telemetry** (MULTI-HOP with firmware doc): robots send telemetry every **5 seconds** over MQTT to the
  ingest service; ingest writes to Kafka topic `fleet.telemetry.v2` (v1 deprecated 2025-09-30).
- **Firmware release**: versions `MAJOR.MINOR.PATCH`; signed with the HSM key; OTA rollout waves 1 % → 10 % → 100 %,
  each wave ≥ 24 h; rollback if battery-fault rate > 0.5 %.
- **Pick-2 specs** (MULTI-HOP with product doc): payload 25 kg; battery 8 h; charges to 80 % in 45 min;
  max speed 1.8 m/s; lidar + 2 depth cameras.
- **ADR-007**: chose PostgreSQL over DynamoDB for fleet state because of relational queries and transactions.
- **ADR-012**: chose Kafka over RabbitMQ for telemetry because of replay and throughput (~200k msgs/s peak).
- **Local dev**: `make dev` starts Docker Compose; secrets via `aws-vault`; never commit `.env`.
- **Postmortem template**: timeline, impact, root cause, contributing factors, action items with owners/dates.

### Product facts (product/)
- **Acme Fleet plans**: Starter (up to 10 robots, ₹40,000/robot/yr), Growth (up to 100, ₹32,000/robot/yr),
  Enterprise (unlimited, custom). All plans include OTA updates; Enterprise adds SSO and a dedicated CSM.
- **Support SLAs**: Starter 2 business days; Growth 8 business hours; Enterprise 1 hour 24×7 for Sev1.
- **Pick-1 vs Pick-2**: Pick-1 payload 15 kg, battery 6 h (end-of-sale 2025-12-31, supported until 2028-12-31).
  Pick-2 facts as in engineering (payload 25 kg, battery 8 h).
- **Release notes**: Fleet 4.2 (2026-02) added zone-based task routing; 4.3 (2026-05) added battery-health
  forecasting; 4.4 (2026-08) added multi-site dashboards.
- **Roadmap H2 FY26-27**: Pick-3 pilot (payload 40 kg) in Q3; not yet announced publicly.
- **Customer FAQ**: data residency = ap-south-1 only; export via CSV/API; robots work offline up to 4 h, then
  sync.

### CONFLICTING PAIR (neither is newer; the system should surface the conflict)
- `engineering/oncall-handbook.md` says on-call handover is **Monday 10:00 IST**.
- `engineering/fleet-team-charter.md` says on-call handover is **Monday 09:30 IST**. Both dated 2026-03.
  (Everything else in both docs is consistent.)

### Restricted docs (restricted/) — only `role in (hr_admin, exec)` may see
- `salary-bands-fy26.md`: Engineering L3 ₹18–24 LPA, L4 ₹24–34 LPA, L5 ₹34–48 LPA, L6 ₹48–70 LPA;
  Product L4 ₹22–30 LPA; People ops L3 ₹10–14 LPA.
- `project-kestrel-memo.md`: confidential memo on acquiring "Nimbus Vision" (a Hyderabad CV startup) for ~₹85 crore;
  diligence lead Karan Shah; target close 2027-01-31.
- `board-minutes-2026-09.md`: Q2 revenue ₹92 crore, headcount plan +60 by March 2027, approve Kestrel diligence.

### Deliberately NOT covered (for unanswerable questions)
- Any stock option / ESOP policy. - Office parking rules. - Pet policy. - Anything about Acme's competitors' pricing.
- Pick-2 maximum operating temperature. - Who the external auditor is. - Any customer names.

### Document list for Acme (target ~38 markdown files)
hr/ (12): leave-policy, parental-leave, probation-and-notice, working-hours, remote-work-policy-v1,
remote-work-policy-v2, learning-budget, expense-policy, travel-policy, performance-cycle, code-of-conduct,
referral-program
it/ (10): onboarding-checklist, password-and-mfa-policy, vpn-guide, laptop-and-mdm, incident-response-runbook,
access-request-process, data-classification, backup-and-restore, phishing-reporting, software-approval
engineering/ (11): branching-and-code-review, deployment-pipeline, oncall-handbook, fleet-team-charter,
slo-and-error-budget, telemetry-pipeline, firmware-release-process, pick2-hardware-overview, adr-007-postgres,
adr-012-kafka, local-dev-setup, postmortem-template (12 → fine)
product/ (6): fleet-plans-and-pricing, support-slas, pick1-vs-pick2, release-notes-fleet-4x, roadmap-h2-fy2627,
customer-faq
restricted/ (3): salary-bands-fy26, project-kestrel-memo, board-minutes-2026-09

---

## Tenant B — Orbit Learning Inc. (`orbit`)

Small ed-tech company (~60 employees), Toronto. Sells "Orbit Classroom", an LMS for high schools. Used to test
**tenant isolation**: nothing here may ever appear in an Acme answer, and vice versa.

### Facts
- CEO Daniel Osei; CTO Lucía Fernández; Head of Ops Hannah Park.
- **Annual leave**: **15 days** (deliberately different from Acme's 24). Sick leave 10 days.
- **Remote**: fully remote company; quarterly in-person week in Toronto.
- **Notice period**: 2 weeks (Ontario standard) — contrast with Acme's 60 days.
- Stack: TypeScript / Node 22 / NestJS, PostgreSQL on Supabase, Vercel for the web app, Stripe billing.
- **Pricing**: Orbit Classroom US$6 per student per year; district plan US$4.50 per student/year above 5,000 students.
- **Data residency**: Canada (ca-central-1); FERPA/PIPEDA notes.
- **Support**: email + chat 08:00–20:00 ET; 1 business day SLA.
- **Incident**: Sev1 → page via Opsgenie; status page `status.orbitclassroom.example`.
- **Deploys**: Vercel preview per PR; production deploy on merge; feature flags via LaunchDarkly.
- **Learning budget**: CA$1,500/year.

### Document list for Orbit (target ~10 markdown files)
hr/: leave-policy, remote-and-travel, notice-and-probation
it/: incident-response, access-and-security-basics
engineering/: stack-overview, deploy-process
product/: pricing, data-residency-and-privacy, support-hours

---

## Writing rules for generated documents
- Realistic internal-doc tone (headings, bullet lists, some tables, an "Owner" and "Last updated" line at the top).
- 300–900 words each. Vary structure; some docs include a short FAQ or a table.
- Every number/name must match this file exactly. Do not invent extra policies that conflict with it;
  harmless filler (e.g. who to contact, examples) is fine.
- Temporal pair: v2 must say "Supersedes remote-work-policy-v1 (2024-01-15)". v1 must NOT mention v2.
- Conflicting pair: the two on-call times must differ exactly as specified; do not reconcile them.
- Restricted docs: add a first line `Classification: Restricted`.
- Multi-hop pairs: `telemetry-pipeline.md` has the 5-second interval + Kafka topic; `firmware-release-process.md`
  mentions telemetry is published by firmware but not the interval. `pick2-hardware-overview.md` has the specs;
  `pick1-vs-pick2.md` compares but only states Pick-1 numbers fully and refers to the hardware overview for Pick-2
  details.
- File names: lowercase kebab-case `.md` as listed.
