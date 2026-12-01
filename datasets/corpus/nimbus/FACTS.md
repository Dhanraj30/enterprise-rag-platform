# Nimbus Vision corpus facts

| Path | Key facts |
|---|---|
| hr/leave-policy.md | Annual leave 20 days; sick leave 8 days; up to 5 days carry-over, use by 31 March; sick certificate for 3+ consecutive days |
| hr/notice-and-probation.md | Notice 30 days (15 during probation); probation 6 months, extendable once by up to 3 months; reviews at month 3 and 6; relieving letter within 7 working days |
| hr/office-and-hybrid.md | In-office 5 days, HITEC City Hyderabad (Cyber Pearl, 4th floor); research team hybrid 2 days/week, Tue/Thu in office; core hours 10:30-16:30 IST |
| it/security-basics.md | MFA mandatory; screen lock 5 minutes; four data classes; report lost device to security@nimbusvision.example; access reviewed quarterly |
| it/incident-process.md | Paging via Opsgenie; escalation if unacknowledged 10 min; SEV1 15 min response, SEV2 30 min; rotation hands over Monday 11:00 IST; review within 5 working days |
| engineering/stack-overview.md | Python/PyTorch, FastAPI, Triton, GCP asia-south1; Python 3.11, Black/Ruff; repos nimbus-models/serving/gateway/sdk/infra |
| engineering/model-release-process.md | Monthly release cadence, first Tuesday; staged rollout 5%/25%/100%; previous version kept 14 days; regression floor; auto-rollback if error rate doubles 10 min |
| engineering/inference-runbook.md | Triton on GKE in asia-south1; alert-response table; node upgrades second Sunday; SEV1 escalation after 30 min; restart pods in thirds |
| product/nimbusedge-overview.md | NimbusEdge vision SDK; capabilities (detection, OCR, classification, inspection, fine-tuning); Python/Java/Android SDKs and REST; model pinning |
| product/pricing.md | US$0.004 per inference up to 50M/month; US$0.0025 above 50M/month; payment terms 30 days; pilots up to 60 days; exceptions need CEO approval |
| product/data-residency.md | India data residency, GCP asia-south1; deletion within 30 days of request; Google Cloud only infra sub-processor; no default image storage |
| research/annotation-guidelines.md | Occluded boxed if >=30% visible; ignore objects <8x8 px; agreement targets 0.85 IoU / 0.90 classification; 10% weekly QC sampling; Tuesday calibration |
| research/eval-protocol.md | Golden set, stress set, fairness slices; metrics per task; max 0.5-point primary drop, 2-point slice drop; 3 runs; 200-prediction human review |
| company/all-hands-2026-09.md | Held 2026-09-25; about 35 people; learning budget Rs 40,000 per year; two pilots converted; Diwali hours end 17:00 |
| company/okrs-h2-fy26.md | 4 objectives; 25 paying customers; 99.9% availability; p99 under 120 ms; 6 releases without rollback; 4 roles to fill; 80% learning-budget use |
