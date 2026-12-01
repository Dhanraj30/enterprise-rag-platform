Classification: Internal

# Model Release Process
Owner: Farhan Siddiqui
Last updated: 2026-08-05

## Cadence
Nimbus ships new models on a monthly release cadence. A release train leaves on the first Tuesday of each month. Models that miss the cut-off wait for the next train unless the CTO approves an out-of-cycle fix for a customer-impacting regression.

## Timeline for a release month
| Working day | Milestone |
|---|---|
| Day 1 | Candidate selection by research and engineering leads |
| Day 3 | Evaluation freeze; results posted per the eval protocol |
| Day 7 | Packaging into the Triton model repository complete |
| Day 10 | Staging deployment and load test |
| Day 14 | Release review meeting; go or no-go |
| Following first Tuesday | Production rollout |

## Entry criteria
A candidate model must:
1. Have a model card with training data summary, intended use and known limitations.
2. Pass the regression suite in the evaluation protocol with no tracked metric dropping below its agreed floor.
3. Meet latency budgets on the reference GPU in staging.
4. Be reproducible: code commit, config and dataset versions recorded.

## Roles
- **Release manager:** a rotating engineer who runs the checklist and communicates status.
- **Research sign-off:** Head of Research or delegate confirms evaluation results.
- **Engineering sign-off:** CTO or delegate confirms performance, security and rollback readiness.

## Rollout
Production rollout is staged: 5% of traffic for one hour, 25% for four hours, then 100%. The release manager watches error rates, latency and drift dashboards. Automatic rollback triggers if the error rate doubles for 10 minutes.

## Rollback
Every release keeps the previous model version live in Triton for 14 days. Rollback is a single config change in `nimbus-serving`, followed by an Opsgenie-visible note in #incidents. Customers pinned to a specific model version are not affected by rollout.

## Communication
The release manager publishes release notes to customer success by the Monday before rollout. Notes list new capabilities, accuracy changes and any deprecations.

## FAQ
**Can customers stay on an old model?** Yes, by pinning a version in the NimbusEdge SDK configuration.

**What if the release review is blocked?** The release manager records the blocker and the model moves to the next train.
