Classification: Internal

# Data Classification Policy

Owner: Arjun Mehta
Last updated: 2025-11-30

## Overview
Acme Robotics classifies information into four levels so employees know how to store, share and protect it. Every document should carry a classification label on its first line.

## The four levels
| Level | Description | Examples |
|---|---|---|
| **Public** | Approved for anyone | Marketing pages, published release notes |
| **Internal** | For employees and approved contractors | Policies, engineering docs, roadmaps for staff |
| **Confidential** | Business-sensitive; need-to-know | Contracts, security findings, unreleased pricing |
| **Restricted** | Highest sensitivity; named individuals only | **Salary data, M&A material, customer PII** |

## Handling rules
- **Public:** can be shared freely once approved by marketing.
- **Internal:** share within Acme; do not post externally.
- **Confidential:** share only with those who need it; use access-controlled folders; do not paste into unapproved tools or AI assistants.
- **Restricted:** accessible only to named roles (for example HR administrators and executives); stored in access-controlled locations, never forwarded by email, and shared only through approved channels.

## Labelling
Documents start with a line such as `Classification: Internal`. If a document has no label, treat it as Internal until the owner confirms otherwise. If it contains personal or financial data, treat it as at least Confidential.

## Storage and transfer
- Store files on approved systems: Confluence, the company Google Drive, GitHub or AWS S3 in `ap-south-1`.
- Encrypt Confidential and Restricted data at rest and in transit.
- Do not store Restricted data on laptops except in approved encrypted folders.
- Use 1Password or approved secure share links for credentials.

## Customer data
Customer personal data (PII) is **Restricted**. Access requires a business need, an approved access request and logging. Sharing such data with a new tool requires a security review (`IT-SECREV`).

## Downgrading and disposal
Only the document owner can lower a classification, with approval from IT & Security. Delete data when its retention period ends and confirm with IT for bulk disposals.

## FAQ
**Is a team org chart Internal?**
Yes.

**Who decides whether something is Confidential or Restricted?**
The owner, in consultation with IT & Security. When in doubt, choose the higher level.

**Can I put Restricted data in Slack?**
No.

**What happens if I mislabel a document?**
Tell IT; labelling mistakes are fixed without penalty if reported promptly.
