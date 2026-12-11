# Sprint plan

The schedule is a focused 5–7 day target. Milestones are gated by their acceptance checks in [SPEC.md](SPEC.md).

| Days | Milestone | Scope |
| --- | --- | --- |
| 1–2 | M0 and M1 | Inventory the host, initialize Python 3.12 and the repository, pin public ABB inputs, normalize and audit both files, and verify chronological splits and the leakage boundary. |
| 3 | M2 — complete | Thirteen cycle-frozen features; three baselines, logistic regression, random forest and default/tuned CPU XGBoost; chronological calibration and validation-only decisions; frozen holdout benchmarks and CLI bundles. Five sequential tuning trials per dataset, at most four training threads. Measured results are in PROGRESS.md. |
| 4 | M3 — complete | Separate budgeted selection and ordering, validate the frozen M2 artifacts, and replay both ABB holdouts at five count budgets. Verify cost optimization on synthetic fixtures, including bounded exact Knapsack and greedy fallback. See [M3 results and commands](PROGRESS.md#2026-12-11--m3-complete). |
| 5–7 | M4 | Finish local serving, workflow UI, drift reporting, retraining, model promotion and rollback, and package a Docker demonstration. |

## Risks and scope decisions

- Published dataset statistics can diverge from the files. Preserve observed executions and record differences in the quality report. Use only independent fixture data for tests.
- Same-cycle repeats can contaminate a pre-execution ranking. Build the feature state at the preceding cycle boundary and retain repeats as separate executions for audit.
- Source costs lack confirmed availability and units. Use earlier observed history for probability baselines. Time-based deployment claims depend on measured live CI telemetry.
- ABB labels are outcomes of executed tests. Replay metrics describe observed cohorts and can overstate coverage available to a policy with selective feedback. The scheduler returns deferred candidates separately for subsequent comprehensive validation.
- Prioritize a reproducible CLI and measurable ranking behavior before serving and UI. Defer the Google dataset beyond this handoff. AWS is optional and deferred.
- M3 ends at verified local scheduling and replay. Live CI integration, GitHub Actions and the remaining service, frontend, packaging and lifecycle work await explicit direction.
- The M2 holdout is now evaluated. It is a reported benchmark, not a fresh model-selection set. Smoothed history beats the validation-selected XGBoost models on holdout AP for both datasets; retain both results without retroactively changing selection. New model-selection claims need a fresh chronological evaluation design.
- M3 pooled recall also favors smoothed history at each partial budget in both datasets. The case-cycle sensitivity analysis gives tuned XGBoost a narrow IOF/ROL lead over smoothed history at 10%. Frozen model choices carry forward.
