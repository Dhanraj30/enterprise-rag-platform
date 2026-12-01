# Corpus expansion — production-like volume, formats and noise (2026-12-02)

Extends `DESIGN.md` (which stays authoritative for all existing facts). Goal: a corpus that behaves like a real
company's: hundreds of documents, mixed formats (MD / PDF / DOCX), long documents, low-information noise, several
policy versions over time, near-duplicate summaries, and a third tenant. All facts below are the only new ground truth.

Layout: Markdown sources live under `datasets/corpus/<tenant>/_source/...` (ignored by ingestion). The build script
`scripts/build_corpus_formats.py` renders them to the ingested tree: `hr/` → DOCX, `engineering/` → PDF, everything
else stays Markdown. So the same policy is never present twice in different formats.

---

## Tenant A — Acme Robotics (additions)

### A1. Employee handbook (1 long doc, ~4,500 words) — `hr/employee-handbook.md`
Consolidates existing HR facts verbatim (leave 24 d, sick 12 d, parental 26/6 weeks, probation 6 months, notice 60/90 d,
core hours 11–16 IST, learning ₹60,000, referral ₹50,000/₹25,000, expenses caps, travel rules, code of conduct) in
one document with 12+ sections. Purpose: long-document chunking and "the same fact exists in a policy doc and the
handbook" (two valid sources). Must not contradict DESIGN.md.

### A2. New temporal pairs (v1 superseded by v2; v2 says "Supersedes <v1> (<date>)")
| Topic | v1 (older) | v2 (newer, wins) |
|---|---|---|
| `hr/expense-policy-v1.md` (effective 2024-04-01) | meals ₹1,000/day domestic, ₹3,000 international; receipts > ₹300 | `hr/expense-policy-v2.md` (effective 2026-04-01): ₹1,500 / ₹4,000; receipts > ₹500 (= DESIGN.md). The existing `expense-policy.md` is **renamed** to v2. |
| `it/password-and-mfa-policy-v1.md` (effective 2023-07-01) | min 10 chars, **forced rotation every 90 days**, MFA optional | `it/password-and-mfa-policy-v2.md` (effective 2025-10-01): min 14, no forced rotation, MFA mandatory (= DESIGN.md). Existing file renamed to v2. |
| `engineering/oncall-handbook-v1.md` (2024-06) | 5 engineers in rotation, allowance ₹6,000/week, handover Monday 10:00 | existing `oncall-handbook.md` becomes v2 (2026-03): 6 engineers, ₹8,000, Monday 10:00 (conflict with charter stays) |

### A3. Near-duplicate / summary distractors
- `hr/leave-policy-summary.md` (~150 words): one-paragraph summary of the leave policy, all numbers identical. Tests dedupe in context assembly.
- `product/fleet-plans-one-pager.md`: pricing table only (Starter ₹40,000, Growth ₹32,000, Enterprise custom), no prose.

### A4. Noise with a few planted facts — `engineering/meeting-notes/` (30 files)
`fleet-weekly-2026-01-06.md` … weekly, 30 Mondays from 2026-01-05 to 2026-07-27 (skip none). 200–350 words each:
attendees (from the People table), 4–6 bullets of routine updates (ticket ids FLEET-41xx…, flaky tests, demos), action
items. Mostly **unimportant**. Planted decisions (exact wording must appear once, in the stated file):
- 2026-02-16: "Decision: telemetry topic `fleet.telemetry.v1` to be fully decommissioned on 2026-03-31; all consumers must be on v2."
- 2026-03-23: "Decision: canary window extended from 15 to 20 minutes for firmware-coupled releases only."
- 2026-05-11: "Decision: Pick-3 pilot customer count capped at 3 for Q3."
- 2026-06-29: "Decision: on-call handover moves to Monday 09:30 IST starting 2026-07-06." ← resolves the conflict pair *by date*; the handbook (v2, March) and charter (March) both predate it. A temporal question "what is the current handover time" should prefer this.

### A5. Incidents — `engineering/incidents/` (12 files), `INC-2026-001.md` … `INC-2026-012.md`
Postmortem template (timeline, impact, root cause, contributing factors, action items). 300–500 words. Planted facts:
- INC-2026-003 (2026-02-11): Sev1, 42 minutes, root cause: expired TLS cert on `ingest.acme-robotics.internal`; action: cert-manager auto-renewal.
- INC-2026-007 (2026-04-22): Sev2, 3 h 10 min, root cause: Kafka consumer lag after partition rebalance; action: increase `max.poll.interval.ms`.
- INC-2026-010 (2026-06-03): Sev1, 18 minutes, root cause: bad firmware wave 1 % rollback triggered by battery-fault rate 0.7 % (> 0.5 % threshold) — demonstrates the rollback rule working.
Other incidents: Sev2/Sev3, plausible, no numbers that contradict DESIGN.md.

### A6. Service runbooks — `engineering/runbooks/` (8 files)
ingest-service, ota-beam-service, fleet-api, telemetry-consumer, billing-sync, auth-okta-integration, postgres-rds, kafka-msk.
400–600 words: purpose, dashboards, alerts, common failures, escalation (PagerDuty), dependencies. Planted:
- fleet-api runbook: "scale out when p95 > 250 ms for 10 minutes (SLO is 300 ms)".
- postgres-rds runbook: "point-in-time recovery window is 35 days (automated snapshots)" (= DESIGN.md backups).

### A7. Customer-facing — `product/release-notes/` (5 files: fleet-4.0 … fleet-4.4)
4.0 (2025-05) GA of multi-robot task queue; 4.1 (2025-10) SSO for Enterprise; 4.2 (2026-02) zone-based task routing;
4.3 (2026-05) battery-health forecasting; 4.4 (2026-08) multi-site dashboards (4.2–4.4 = DESIGN.md). Existing
`release-notes-fleet-4x.md` is **deleted** in favour of these five.

### A8. Restricted additions — `restricted/` (2 files)
- `comp-review-fy26-cycle-notes.md`: "Classification: Restricted"; calibration notes, references salary bands, names no real salaries beyond DESIGN.md bands.
- `vendor-contract-nimbus-nda.md`: NDA summary with Nimbus Vision dated 2026-10-02; counterparty CEO "Aditi Rao".

Totals after expansion (Acme): 43 + 1 + 3 (v1s) + 2 + 30 + 12 + 8 + 5 − 1 + 2 ≈ **105 documents**, three formats.

---

## Tenant C — Nimbus Vision Pvt. Ltd. (`nimbus`) — new, 15 docs
Hyderabad computer-vision startup (~35 people), the acquisition target in Acme's restricted memo. Its own tenant:
**nothing here may surface in Acme or Orbit answers**, and Acme's Kestrel memo must never surface for Nimbus users.

People: CEO Aditi Rao; CTO Farhan Siddiqui; Head of Research Kavya Menon.
Facts: annual leave **20 days**; sick 8; notice 30 days; fully in-office (Hyderabad, HITEC City) except research team
hybrid 2 days; stack: Python/PyTorch, FastAPI, Triton inference server, GCP `asia-south1`; product "NimbusEdge" vision
SDK, pricing US$0.004 per inference (volume tiers to US$0.0025 above 50M/month); model release cadence monthly;
incident paging via Opsgenie; data residency India; learning budget ₹40,000.
Docs (md): hr/leave-policy, hr/notice-and-probation, hr/office-and-hybrid, it/security-basics, it/incident-process,
engineering/stack-overview, engineering/model-release-process, engineering/inference-runbook, product/nimbusedge-overview,
product/pricing, product/data-residency, research/annotation-guidelines, research/eval-protocol, company/all-hands-2026-09.md,
company/okrs-h2-fy26.md.

---

## Writing rules (in addition to DESIGN.md)
- Dates in ISO `YYYY-MM-DD`. Every doc: `Classification:` first line, title, Owner, Last updated.
- Meeting notes and incidents must be *boring* except for the planted lines — realistic noise is the point.
- Planted decision/fact wording must appear exactly once in the stated file and nowhere else.
- No facts about Nimbus inside Acme docs beyond what DESIGN.md already has in the restricted memo + the NDA summary.
