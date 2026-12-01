Classification: Internal

# Inference Service Runbook
Owner: Farhan Siddiqui
Last updated: 2026-09-10

## Purpose
Operational guide for the on-call engineer handling the Triton-based inference fleet in GCP `asia-south1`. Read this alongside the incident process.

## Architecture in one paragraph
Requests reach a FastAPI gateway, which authenticates the caller, meters usage and forwards to Triton pods on GKE GPU node pools. Triton loads models from the model repository bucket. Metrics flow to Prometheus; alerts page through Opsgenie.

## Key dashboards
- **Inference Overview:** requests per second, p50 and p99 latency, error rate.
- **GPU Health:** utilisation, memory, temperature per node.
- **Model Versions:** active versions per model and traffic split.

## Common alerts and responses
| Alert | Likely cause | First action |
|---|---|---|
| High p99 latency | Batch queue backing up | Check queue depth; scale Triton replicas |
| 5xx rate elevated | Bad model load or OOM | Check pod logs; roll back model version |
| GPU memory > 90% | Large batch sizes or leak | Restart pod; lower max batch size |
| Model load failure | Corrupt artifact | Re-pull from bucket; verify checksum |
| Metering lag | Gateway queue stall | Restart metering worker; confirm no lost events |

## Useful commands
- `kubectl -n inference get pods -o wide` to see pod placement.
- `kubectl -n inference logs <pod> -c triton --tail=200` for server logs.
- `make rollback MODEL=<name> VERSION=<n>` from `nimbus-serving`.
- `curl localhost:8000/v2/health/ready` inside a pod for readiness.

## Scaling
Horizontal pod autoscaling reacts to queue time. For known load spikes, such as customer launches, ask customer success to share a forecast and pre-scale. Node pool changes go through Terraform; emergency scaling may use the console but must be backported to code within one working day.

## Maintenance
- GKE node upgrades are done on the second Sunday of the month, in the early morning.
- Old model versions are pruned from the repository after the 14-day retention window.
- Dashboards and alert thresholds are reviewed each quarter.

## Escalation
If the primary on-call has not stabilised the service within 30 minutes of a SEV1, bring in the secondary and the CTO through Opsgenie. Capture commands you run in the incident doc.

## FAQ
**Can I restart all Triton pods at once?** No. Restart in thirds to avoid a capacity gap.

**Where are model repository paths documented?** In the README of `nimbus-serving`.
