# Sprint plan

The schedule is a focused 5–7 day target. Milestones are gated by their acceptance checks in [SPEC.md](SPEC.md).

| Days | Milestone | Scope |
| --- | --- | --- |
| 1–2 | M0 and M1 | Inventory the host, initialize Python 3.12 and the repository, pin public ABB inputs, normalize and audit both files, and verify chronological splits and the leakage boundary. |
| 3 | M2 — complete | Thirteen cycle-frozen features; three baselines, logistic regression, random forest and default/tuned CPU XGBoost; chronological calibration and validation-only decisions; frozen holdout benchmarks and CLI bundles. Five sequential tuning trials per dataset, at most four training threads. Measured results are in PROGRESS.md. |
| 4 | M3 — complete | Separate budgeted selection and ordering, validate the frozen M2 artifacts, and replay both ABB holdouts at five count budgets. Verify cost optimization on synthetic fixtures, including bounded exact Knapsack and greedy fallback. See [M3 results and commands](PROGRESS.md#2026-12-11--m3-complete). |
| 5–7 | M4 — complete | Import the frozen strategy results into local MLflow, register the validation-selected bundles and historical references, add optional live tracking, and verify the DVC graph against M2 and M3. See [M4 results and commands](PROGRESS.md#2026-12-11--m4-complete). |
| 2026-12-11 | M5 — complete | Versioned localhost API for frozen artifacts, both scheduling modes, SQLite history, MLflow metadata and DVC lineage. Verified with the full Python suite and loopback HTTP. |
| 2026-12-11 | M6 — complete | Local React dashboard for overview, both scheduling modes, benchmark comparison, registry and lineage. Verified with Playwright against FastAPI and a production-preview replay. Monitoring remains reserved for M7. |
| 2026-12-11 | M7 — complete | Versioned monitoring and trigger policy, chronological ABB replay, sequential challenger training, per-policy registry aliases, explicit promotion and rollback, and read-only dashboard evidence. See the protocol in ARCHITECTURE.md and measured results in PROGRESS.md. |
| 2026-12-11 | M8 — locally verified | Standalone pytest planning and full-suite execution, self-integration and isolated ContextForge evidence, local fixture demo, GitHub Actions and Docker packaging. Measured checks and external validation status are in PROGRESS.md. |
| 2026-12-11 | M9A — complete | Final verification and conditional source-only release decision. See the [final technical audit](docs/FINAL_AUDIT.md). |
| 2026-12-11 | M9B — complete | Portfolio README, redistribution-safe Playwright gallery, security and licensing disclosures, release inventory, and [publication materials](docs/PUBLICATION.md). |

## Risks and scope decisions

- Published dataset statistics can diverge from the files. Preserve observed executions and record differences in the quality report. Use only independent fixture data for tests.
- Same-cycle repeats can contaminate a pre-execution ranking. Build the feature state at the preceding cycle boundary and retain repeats as separate executions for audit.
- Source costs lack confirmed availability and units. Use earlier observed history for probability baselines. Time-based deployment claims depend on measured live CI telemetry.
- ABB labels are outcomes of executed tests. Replay metrics describe observed cohorts and can overstate coverage available to a policy with selective feedback. The scheduler returns deferred candidates separately for subsequent comprehensive validation.
- Prioritize a reproducible CLI and measurable ranking behavior before serving and UI. Defer the Google dataset beyond this handoff. AWS is optional and deferred.
- M3 evidence describes local scheduling and replay. M8 repository evidence uses its own prospective manifests and history.
- The M2 holdout is now evaluated. It is a reported benchmark, not a fresh model-selection set. Smoothed history beats the validation-selected XGBoost models on holdout AP for both datasets; retain both results without retroactively changing selection. New model-selection claims need a fresh chronological evaluation design.
- M3 pooled recall also favors smoothed history at each partial budget in both datasets. The case-cycle sensitivity analysis gives tuned XGBoost a narrow IOF/ROL lead over smoothed history at 10%. Frozen model choices carry forward.
- M4 keeps offline artifacts local and uses the recorded winning XGBoost configurations for reproducibility without another hyperparameter search. The registry exposes the validation selection and the reference baseline as distinct roles. Live CI data collection and decisions about promotion require later milestones.

- M7 uses the previously observed ABB holdouts for exploratory retrospective replay. Follow the frozen comparison protocol and give any future independent assessment a new chronological cohort.

- M8 uses independent fixtures for CI and the offline dashboard. The real suites provide prospective coverage and timing evidence from the current checkouts. The deliberate fixture failure demonstrates ordering. Fresh natural failures and a chronological comparison are prerequisites for effectiveness claims.
- M8 local checks are complete. Hosted CI requires a published checkout. Container build and runtime checks require Docker Engine, Buildx and Compose. Source-only publication requires explicit direction. Public deployment remains deferred.
