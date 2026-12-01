Classification: Internal

# NimbusEdge Pricing
Owner: Aditi Rao
Last updated: 2026-08-18

## Summary
NimbusEdge cloud inference is billed per inference. This page describes the standard price list, the volume tier and how sales may discuss them with customers.

## Price list
| Tier | Monthly volume | Price per inference |
|---|---|---|
| Standard | Up to 50M inferences per month | US$0.004 |
| Volume | Above 50M inferences per month | US$0.0025 |

The volume price applies to inferences above the 50M monthly threshold in a given billing month. Usage resets on the first day of each month.

## What counts as an inference
- One image submitted to a detection, OCR, classification or inspection endpoint counts as one inference.
- Each frame processed from a video stream counts separately.
- Failed requests returning a server-side error are not billed.
- On-device inference with a bundled model is not metered by volume; it is licensed under a separate agreement.

## Invoicing
- Invoices are issued monthly in US dollars, or in INR for Indian customers at the rate set in the contract.
- Payment terms are 30 days from invoice date.
- Applicable taxes are added per Indian regulations.

## Discounts and exceptions
Sales may not offer prices different from this list without written approval from the CEO. Pilot programmes of up to 60 days with a capped number of free inferences can be approved by the Head of Sales. Fine-tuning projects are quoted separately.

## Talking points for sales
- Pricing is transparent and has no minimum commitment on the Standard tier.
- Volume customers benefit automatically; no renegotiation is needed when usage crosses the threshold.
- Model upgrades from the monthly release train come at no extra cost.

## FAQ
**Is there a free tier?** Not standing. Pilots are handled case by case.

**Can a customer pre-pay?** Yes, via a contract; the per-inference prices remain as in the list.

**Do pinned older model versions cost less?** No. The price is the same for all versions.

**Who updates this page?** The CEO's office, after any approved change to pricing.
