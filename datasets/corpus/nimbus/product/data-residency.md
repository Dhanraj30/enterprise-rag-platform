Classification: Internal

# Data Residency
Owner: Farhan Siddiqui
Last updated: 2026-06-17

## Commitment
Nimbus Vision commits to India data residency for customer content processed by NimbusEdge cloud services. Customer images, video frames, labels and inference results are stored and processed only in Google Cloud's `asia-south1` region in Mumbai, India.

## What is covered
| Data | Residency |
|---|---|
| Images and frames sent for inference | India only |
| Customer-provided training and fine-tuning data | India only |
| Inference results and logs containing content | India only |
| Billing and account metadata | May be processed by approved SaaS tools |
| Aggregated, anonymous usage metrics | May be processed outside India |

## How it is enforced
- Production GCP projects use organisation policies restricting resource locations to `asia-south1`.
- Storage buckets are regional, not multi-region.
- Backups stay in the same region.
- Engineering access to customer content is limited, logged and reviewed quarterly.
- Support staff may view customer content only with a ticket and customer consent.

## Retention
By default, images sent for inference are not stored after the response is returned, apart from short-lived buffers lasting minutes. Customers who opt into storage for fine-tuning can request deletion at any time; deletion is completed within 30 days of the request and confirmed in writing.

## Sub-processors
Our only infrastructure sub-processor for customer content is Google Cloud. Any proposed new sub-processor needs CTO approval, a security review and notice to customers.

## Responding to customer questions
Sales and customer success can state that customer content stays in India. They should not promise anything about data residency for third-party tools used by customers themselves. Contractual wording is maintained by the CEO's office; route security questionnaires to security@nimbusvision.example.

## FAQ
**Does on-device mode send data anywhere?** No customer images leave the device unless the customer app sends them.

**Can a customer request a different region?** Not at present. Other regions are not on the roadmap for this half.

**What about employees travelling abroad?** They must not access customer content outside India without written approval; see the security basics.
