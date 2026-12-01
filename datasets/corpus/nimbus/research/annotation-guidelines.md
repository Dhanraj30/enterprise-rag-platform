Classification: Internal

# Annotation Guidelines
Owner: Kavya Menon
Last updated: 2026-05-27

## Purpose
These guidelines keep labels consistent across annotators, projects and customers. Consistent labels are the largest single driver of model quality at Nimbus, so please read them before touching an annotation queue.

## General principles
- Label what is visible, not what you infer.
- When in doubt, escalate rather than guess.
- Be consistent: follow the label definitions even when a different choice seems reasonable.
- Never share images outside the annotation tool.

## Bounding boxes
- Boxes should be tight: edges touch the visible extent of the object.
- Occluded objects are boxed only if at least 30% is visible, and marked `occluded`.
- Truncated objects at the image border are boxed up to the border and marked `truncated`.
- Do not label objects smaller than 8x8 pixels.

## Text and OCR
- Transcribe text exactly as printed, including spelling errors and punctuation.
- Use language tags for each line (for example `en`, `hi`, `te`).
- Mark illegible text as `[illegible]`; do not guess characters.

## Classification labels
| Situation | Instruction |
|---|---|
| Image fits two labels | Choose the dominant subject; add a secondary tag if allowed |
| Image is blurred beyond recognition | Label `unusable` |
| Contains people's faces | Apply `contains_face`; no identification beyond the label set |

## Quality control
- Every annotator's first 100 items are reviewed in full.
- After that, 10% of items are sampled for review each week.
- The target inter-annotator agreement is 0.85 on box IoU at 0.5 and 0.90 on classification labels.
- Annotators below target receive coaching, not penalties.
- Disputes are resolved in the Tuesday calibration session.

## Sensitive content
If you encounter disturbing, personal or unlawful content, mark it `flagged`, skip it and tell the research lead. Do not discuss the content in public channels.

## Tooling
Annotation is done in the internal tool hosted in `asia-south1`. Export is done only by research staff and recorded in the dataset registry with a version number.

## FAQ
**Can I label from my phone?** No. Use a company laptop.

**What if a guideline conflicts with a customer's request?** Raise it with the research lead; guideline changes are versioned.

**How are guideline updates communicated?** Posted in #annotation with a changelog entry.
