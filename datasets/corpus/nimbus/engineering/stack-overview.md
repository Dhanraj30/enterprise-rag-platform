Classification: Internal

# Engineering Stack Overview
Owner: Farhan Siddiqui
Last updated: 2026-06-24

## Summary
This page is the starting point for new engineers. It describes the languages, frameworks and cloud services behind NimbusEdge and our internal research tooling.

## Core stack
| Layer | Technology |
|---|---|
| Model training and research | Python with PyTorch |
| Service APIs | FastAPI |
| Model serving | Triton Inference Server |
| Cloud | Google Cloud Platform, region `asia-south1` (Mumbai) |
| Containers and orchestration | Docker, GKE |
| Artifact storage | GCS buckets, regional |
| Monitoring and paging | Prometheus, Grafana, Opsgenie |
| CI | GitHub Actions |

## How the pieces fit
Researchers train and evaluate models in PyTorch on the GPU training cluster. Approved checkpoints are exported to ONNX or TorchScript, optimised with TensorRT where useful, and packaged into a Triton model repository. Triton serves the models inside GKE pods. FastAPI gateway services sit in front, handling authentication, request validation, metering and routing. The NimbusEdge SDK, distributed to customers, talks to these gateways for cloud inference and ships quantised models for on-device use.

## Repositories
- `nimbus-models`: training code, configs and evaluation scripts.
- `nimbus-serving`: Triton model repository layouts and deployment manifests.
- `nimbus-gateway`: FastAPI services for metering, auth and routing.
- `nimbus-sdk`: client SDKs and sample apps.
- `nimbus-infra`: Terraform for GCP resources.

## Conventions
- Python 3.11, formatted with Black and linted with Ruff; type hints expected in new code.
- Every service exposes `/healthz` and Prometheus metrics at `/metrics`.
- Infrastructure changes go through Terraform pull requests with a second reviewer.
- Experiments are tracked with run IDs recorded in the model card.
- Two reviewers are required for changes to the gateway billing path.

## Environments
Development, staging and production run in separate GCP projects. All three are in `asia-south1`; production customer data does not leave the region (see the data residency document). Staging uses a scaled-down GPU pool.

## Getting started
1. Request GitHub and GCP access from the CTO's office.
2. Clone `nimbus-models` and run `make bootstrap`.
3. Run the sample FastAPI service locally against a CPU Triton container.
4. Ask in #eng-help; every new hire gets a buddy for the first month.

## FAQ
**Why Triton rather than a custom server?** Dynamic batching, multi-framework support and mature metrics.

**Can I use another language for a service?** Propose it in the architecture review; the default is Python.
