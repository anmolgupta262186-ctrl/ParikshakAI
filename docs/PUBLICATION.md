# Source-only publication preparation

## GitHub repository description

CI test prioritization with failure-risk ranking, budgeted scheduling, standalone pytest integration, and a reproducible local ML lifecycle.

## Recommended topics

`test-prioritization`, `pytest`, `continuous-integration`, `mlops`, `mlflow`, `dvc`, `xgboost`, `knapsack`, `fastapi`, `react`

## Proposed v1.0.0 release notes

ParikshakAI is a local CI test prioritization workbench. It ranks tests using earlier outcomes, builds count- or cost-budgeted plans, and keeps deferred tests in the required pytest execution cohort. The offline demo runs a generated pytest fixture and exposes measured schedules, outcomes, and MLflow baseline versions in the dashboard.

- Reproduced 51,947 holdout scores and 17,170 scheduling rows across two pinned ABB datasets. Smoothed history beat validation-selected XGBoost on both observed holdouts by average precision and pooled failure recall at a 10% count budget.
- Verified bounded exact Knapsack against 120 exhaustive-search comparisons and measured 7.99 ms median count scheduling for 10,000 synthetic candidates.
- Verified controlled adaptive promotion and rollback and exercised both pytest modes on ParikshakAI and ContextForge with full required node coverage.

This proposed release includes original source, source pins, reproduction instructions, and screenshots. Keep industrial data and derived artifacts local. Known DVC dependency advisories constrain usage to a trusted local environment. Hosted CI passed successfully. Docker runtime verification remains pending. [Technical audit](FINAL_AUDIT.md) · [Security policy](../SECURITY.md) · [Data attribution](THIRD_PARTY.md)

## Resume bullets

- Built a reproducible CI test-prioritization benchmark covering 57,854 ABB test executions across 672 cycles, with 13 pre-cycle features and seven strategies per dataset.
- Reproduced 51,947 holdout scores and 17,170 scheduling results with DVC, and showed that smoothed historical risk beat validation-selected XGBoost on both retrospective holdouts.
- Implemented mandatory-aware count and cost scheduling, validated exact Knapsack with 120 exhaustive comparisons, and measured 7.99 ms median count scheduling for 10,000 synthetic candidates.
- Built a standalone pytest planner and MLflow lifecycle with verified promotion and rollback. Exercised both pytest modes on ContextForge with all 129 required nodes accounted for per run.

## Publication checklist

- Confirm the release diff contains source, lockfiles, DVC pointers, documentation, and approved screenshots.
- Keep raw and normalized ABB data, derived exports and model bundles, local databases, caches, environments, and credentials outside the release.
- Include Apache 2.0, industrial data attribution, dependency advisory disclosures, and the trusted-local-use scope.
- Obtain explicit maintainer direction before staging, committing, pushing, creating a GitHub repository, or publishing v1.0.0.
- Inspect the actual publication commit and outgoing history immediately before pushing.
- Record the first hosted workflow result before adding any CI badge. Record a Docker build and loopback smoke separately before claiming runtime verification.
- Keep public production deployment deferred.
