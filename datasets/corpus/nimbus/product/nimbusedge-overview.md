Classification: Internal

# NimbusEdge Product Overview
Owner: Aditi Rao
Last updated: 2026-07-30

## What is NimbusEdge
NimbusEdge is Nimbus Vision's computer-vision SDK. It lets customers add visual understanding, such as object detection, text reading and quality inspection, to their applications without building their own models. The SDK runs either as a cloud-inference client calling Nimbus-hosted models, or with quantised models embedded in the customer's own app.

## Capabilities
| Capability | Description |
|---|---|
| Object detection | Locates and classifies objects in images and video frames |
| OCR | Reads printed and handwritten text, including common Indian scripts |
| Image classification | Tags images against customer-defined label sets |
| Quality inspection | Flags defects against reference images |
| Custom fine-tuning | Adapts base models using customer-labelled data |

## Platforms
- Python and Java SDKs for server-side use.
- Android SDK for on-device and hybrid use.
- REST API for any other environment.

## Typical customers
Small and mid-sized businesses in retail, logistics, manufacturing and fintech who want visual intelligence but lack a dedicated machine-learning team. Typical use cases include shelf monitoring, document capture and parcel inspection.

## How it works
1. The customer obtains an API key from the Nimbus console.
2. The SDK sends images, or uses a bundled model for on-device inference.
3. Results return as structured JSON with confidence scores.
4. Usage is metered per inference for billing (see the pricing document).

## Release rhythm
Model improvements reach customers through the monthly release train. SDK version numbers follow semantic versioning, and customers may pin model versions to keep results stable across releases.

## Support
- Documentation portal with quick-starts and sample apps.
- Email support during business hours in India for all customers.
- Priority support available on negotiated contracts.

## Roadmap themes for the current half
- Faster on-device models for mid-range Android devices.
- Improved handwriting recognition.
- Self-serve fine-tuning in the console.

## FAQ
**Does NimbusEdge work offline?** On-device mode does, with the bundled quantised model.

**Where is cloud inference processed?** In India; see the data residency document.

**Can customers see why a model made a prediction?** Confidence scores and bounding boxes are returned; richer explanations are on the roadmap.
