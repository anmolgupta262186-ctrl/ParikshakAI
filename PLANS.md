# Sprint plan

The schedule is a focused 5–7 day target. Milestones are gated by their acceptance checks in [SPEC.md](SPEC.md).

| Days | Milestone | Scope |
| --- | --- | --- |
| 1–2 | M0 and M1 | Inventory the host, initialize Python 3.12 and the repository, pin public ABB inputs, normalize and audit both files, and verify chronological splits and the leakage boundary. |
| 3 | M2 | Add history baselines and compact supervised experiments. Record metrics per dataset using pinned inputs and complete cycles. Cap total CPU training parallelism at four threads. |
| 4 | M3 | Select tests under a cost budget, compare simple ranking rules, and wire the selection artifact into a GitHub Actions workflow. Label cost simulations and measure real pytest timing separately. |
| 5–7 | M4 | Finish local serving, workflow UI, drift reporting, retraining, model promotion and rollback, and package a Docker demonstration. |

## Risks and scope decisions

- Published dataset statistics can diverge from the files. Preserve observed executions and record differences in the quality report. Use only independent fixture data for tests.
- Same-cycle repeats can contaminate a pre-execution ranking. Build the feature state at the preceding cycle boundary and retain repeats as separate executions for audit.
- Source costs lack confirmed availability and units. Use earlier observed history for probability baselines. Time-based deployment claims depend on measured live CI telemetry.
- ABB labels are outcomes of executed tests. Replay metrics describe observed cohorts and can overstate coverage available to a policy with selective feedback. Include periodic full-suite runs when demonstrating the real CI integration.
- Prioritize a reproducible CLI and measurable ranking behavior before serving and UI. Defer the Google dataset beyond this handoff. AWS is optional and deferred.
