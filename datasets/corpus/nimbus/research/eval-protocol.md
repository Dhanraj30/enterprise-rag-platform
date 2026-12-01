Classification: Internal

# Model Evaluation Protocol
Owner: Kavya Menon
Last updated: 2026-08-12

## Goal
Every model that may reach customers must be evaluated the same way, so that results are comparable from one monthly release to the next. This protocol defines datasets, metrics and reporting.

## Evaluation datasets
- **Golden set:** fixed, versioned, hand-verified images per task; never used for training.
- **Customer-like sets:** sampled from anonymised, consented customer distributions for retail, logistics and manufacturing.
- **Stress set:** low light, motion blur, compression artefacts, unusual angles.
- **Fairness slices:** subsets across lighting conditions, camera types and scripts for OCR.

Datasets are registered in the dataset registry. A change to the golden set requires sign-off from the Head of Research and a new version number.

## Metrics
| Task | Primary metric | Secondary |
|---|---|---|
| Object detection | mAP at IoU 0.5:0.95 | Recall at fixed precision |
| OCR | Character error rate | Word error rate |
| Classification | Top-1 accuracy | Macro F1 |
| Inspection | F1 for defect class | False-alarm rate |
| All | p50 and p99 latency on reference GPU | Model size |

## Procedure
1. Freeze the candidate checkpoint and record the commit, config and dataset versions.
2. Run the evaluation harness with fixed seeds; run it three times and report mean and spread.
3. Compare against the current production model on every metric and slice.
4. Fill in the evaluation report template and attach it to the model card.
5. Present at the weekly research review before the evaluation freeze.

## Regression rules
- No primary metric may drop more than 0.5 points versus production on the golden set.
- No slice may drop more than 2 points without a documented reason.
- Any regression must be explained in the report and approved by the Head of Research.

## Reproducibility
Evaluation runs use pinned container images. Results are stored with run IDs so any number in a release note can be traced to code and data.

## Human review
A random sample of 200 predictions per task is reviewed by an annotator for failure patterns, with notes added to the report.

## FAQ
**Can I tune on the golden set?** No. If it leaks into training, it must be retired and replaced.

**Who owns the harness?** The research engineering sub-team under Kavya Menon.

**What if results are borderline?** Escalate to the release review for a decision.
