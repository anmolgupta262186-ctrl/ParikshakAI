# M9A final technical audit

## Release decision

**The local source and generated demonstration are suitable for GitHub publication with the security limitations below disclosed. General deployment and a security-cleared packaged release remain on hold.** This audit covers the M8 base `d28507b16a6074df47c3d818de7c1b4354cab338` and the working-tree stabilization changes. Publication requires the maintainer's separate decision. Docker runtime and hosted GitHub Actions are open checks.

Two independent local checkouts exercised the distinct user journeys. One ran the demo with no ABB CSVs, frozen bundles or original databases. The other fetched the pinned upstream files and rebuilt the industrial benchmark. These are different reproducibility claims. A new checkout can compute the industrial results. Authenticating the exact original registry or original binary artifacts additionally requires the operator's preserved reference store.

## Findings and disposition

| Severity | Evidence and consequence | Disposition |
| --- | --- | --- |
| High | A failed pytest discovery followed by successful recollection could return success. Ingestion also discarded any process status accompanied by a stale event, including a timeout during shutdown. Either could turn an abnormal CI run green. | Fixed in `pytest_ci/runner.py`. Aggregate the discovery status and suppress only the reporter's designated stale exit 6. Regression coverage exercises a failing first collection with a passing fallback and a stale signal followed by exit 124. |
| High | Adaptive promotion accepted the intermediate MLflow decision `eligible` before the round ranked all eligible challengers. An interruption or concurrent operator could promote a runner-up. Manual promotion could also omit the decision cutoff in the journal. | Fixed in `monitoring/replay.py` and `lifecycle.py`. Persist the winning decision after ranking, require selected or awaiting-approval state, and record the verified version cutoff for manual promotion. Tests exercise rejection of an unfinished round and the persisted cutoff. |
| High | The locked CPython DVC stack brings in orjson 3.13.0 via dvc-data and sqltrie. Four advisories cover serialization memory corruption, a released-view read and key confusion. | Open upstream dependency risk. The project paths found using this package are local DVC operations. Use trusted pinned inputs and operator-controlled stores. General untrusted-input deployment remains on hold. |
| Medium | DiskCache 5.6.3, used by dvc-data, can deserialize pickle from writable caches. | Open. Treat write access to the DVC cache as code-execution trust. No fixed release was identified. |
| Medium | Looking up a missing node through a defaultdict inserted an empty record and inflated `started_count`. | Fixed. A timed-out two-test fixture now asserts one started, one interrupted, one missing. Existing complete execution fingerprints still match. |
| Medium | The industrial comparison program referenced by historical reproduction instructions lived in an ignored verification directory. Operators with original references could regenerate the outputs but lacked the comparison program in a clone. | Added `scripts/compare-frozen.py` with explicit original and reproduction directory arguments. Verified it against all 14 strategy exports. |
| Low | On IOF/ROL tuned XGBoost, independently recomputing Brier in double precision from the CSV gives 0.19231475326820674. The frozen report gives 0.19231475360708633. | Explained by the input dtype. Passing the same scores as float32 to the locked sklearn reproduces the reported value exactly. The displayed four-decimal result and model decisions agree. |
| Low | Frozen MLflow packages declare pandas 3.1.2. The current lock uses 3.0.6 for Evidently compatibility. | Kept original packages. All 14,842 alias probabilities matched exactly in this environment. Compatibility on other stacks is unverified. |
| Low | The registry experiment summary counts runs by traversing MLflow pages. Some report endpoints filter local artifact rows before slicing the response. | Response and scheduling limits are enforced. Read cost can grow with the operator's store. Verified on the measured datasets only. |

No critical application defect was confirmed. Severity above reflects exposure in the documented loopback, operator-owned workflow. The Python advisories preclude a clean dependency-security verdict.

## Requirements traceability

Each functional row follows one acceptance row of SPEC.md. Status applies to the stated local scope.

| SPEC requirement | Status | Source and exercised evidence |
| --- | --- | --- |
| M0 isolated Python 3.12, lock, package, CLI, config | Fully implemented and verified | `pyproject.toml`, `uv.lock`, `sources.py`, CLI and clean locked installation, fetch and fixture execution. |
| M1 verified download, normalization, accounting | Fully implemented and verified | `sources.py`, `abb_csv.py`, `ingest.py`, `audit.py`. Fresh downloads passed size/SHA checks. Both regenerated SQLite files matched original bytes. Parser and quarantine tests cover malformed, duplicate and conflicting rows. |
| M1 identities, leakage boundary, chronological splits | Fully implemented and verified | `storage.py`, `features.py`, pipeline and feature tests. Compare prior counts for every eligible record. Unknown-cycle corruption suppresses splitting. Repeat identities and all whole-cycle assignments reproduced. |
| M2 seven strategies, 13 features, selection, calibration, reports, resources | Fully implemented and verified | `experiments.py`, `models.py`, `metrics.py`, feature and experiment tests. Seven frozen configurations per dataset reproduced. Original five-trial evidence inspected, fresh reproduction used zero search trials. |
| M3 label-free scheduler, frozen replay and independent cost checks | Fully implemented and verified | `scheduling/`, `m3_inputs.py`, `replay.py`. All 17,170 deterministic per-cycle results matched. Exhaustive fixture comparisons, infeasible mandatory constraints, invalid inputs, fallback and deferrals exercised. |
| M4 historical import, live tracking, registry and five DVC stages | Fully implemented and verified | `tracking.py`, `registry.py`, `dvc.yaml`, raw DVC pointers. Idempotent import, live-fit fixture, separate evaluation, alias equivalence and fresh industrial DVC reproduction. The tracked lock records the historical M4 pipeline. |
| M5 local API, validated cohorts, bounded scheduling, persistence and errors | Fully implemented and verified for the specified datasets | `api/`, `test_api.py`, loopback smoke. Saved and unsaved schedules, exports, deletes, errors and degraded reads exercised. Large-store read cost is a limitation above. |
| M6 API-backed dashboard and measured views | Fully implemented and verified | `frontend/src/pages/` and both Playwright suites cover scheduling, comparison, registry, lineage, monitoring, partial outage and responsive navigation. M7 supersedes the placeholder. |
| M7 monitoring, fixed challengers, promotion/reconciliation/rollback | Fully implemented and verified locally | `monitoring/`, primary replay files, journal, registry and synthetic lifecycle tests. Includes interrupted acknowledgements and restoration after an alias write error. |
| M8 prospective pytest discovery, budgets, execution and ingestion | Fully implemented and verified locally | `pytest_ci/`, isolated fixture tests and six re-ingested actual execution records. Distinct manifest and current cohort coverage, changed collections, setup errors, retries, skips, missing protocols and mandatory candidates exercised. |
| M8 fixture, real repository evidence, CI and packaging | Implemented but partially verified | Both real-repository recordings checked from stored phase events. Fresh fixture and browser suite ran here. Workflows linted and Compose schema validated. Hosted execution pending and container runtime blocked. |

| Additional SPEC contract | Status and evidence |
| --- | --- |
| Host and resource constraints | Fully implemented and verified on the local Ubuntu target. Python 3.12.16, CPU XGBoost, sequential strategy fits. Effective native pools at most four and BLAS one during fixed-recipe fits. IDE choice has no runtime acceptance test. |
| Streaming M1, dataset isolation, repeatability and failure preservation | Fully implemented and verified. CSV rows stream into a staged SQLite database, then the file is replaced. Integrity failures preserve the previous snapshot. Both clean reconstructions matched. Cycle and quality summaries require auxiliary memory. |
| Measured inputs, scheduler latency and cost provenance | Fully implemented and verified for count replay, synthetic costs and measured pytest phases. Industrial wall-time optimization and cost-weighted evaluation deferred because point-in-time durations and units are unknown. |
| Loopback binding, CORS, local artifacts, lockfiles and Git hygiene | Verified for local services and source inventory. Container host-port bindings verified statically. Docker networking and effective runtime isolation blocked. Timing, RSS and serialized bytes are run-specific. |
| Required technology stack | Local Python/ML/data stack, React/Tailwind and pytest verified. Docker and hosted Actions partially verified as above. Optional AWS deferred. |
| ABB evaluation scope and adaptive evaluation limits | Verified. Retrospective observed-execution replay, full earlier-cycle feedback and exploratory reuse of observed holdouts are explicit. Independent prospective validation deferred pending fresh telemetry. |
| Prospective pytest contract | Verified on the generated and recorded cohorts. Exact node IDs, Beta(1,1) risk and prior phase-duration medians, one-second configurable cold estimate, integer microsecond costs, full deferred execution and distinct-node coverage. Line/branch coverage requires separate project instrumentation. |

No required M0–M8 functional row was wholly unimplemented. External execution and prospective effectiveness are separate from local implementation acceptance.

## ML and optimization evidence

The fresh inputs yielded 25,594 Paint Control executions across 352 cycles and 32,260 IOF/ROL executions across 320 cycles, all accepted. Source Id identifies an execution. Recurring Name is an empirical test-case key within each dataset. Published case counts and prior-outcome prepend chains support this interpretation. Renames and retry intent remain unknown. The IOF/ROL published row total differs by 1,941.

The feature projector emits the entire cycle before updating case state. Source history can include same-cycle outcomes and stays outside the 13 estimator columns along with verdict, runtime, timestamps and IDs. Whole train/calibration/selection/holdout ranges were 1–246/247–272/273–299/300–352 and 1–224/225–248/249–272/273–320 respectively. Train-only preprocessing precedes early-validation sigmoid fitting. Late validation selects calibration, hyperparameters, the F1 threshold and the AP winner. Shared late-validation decisions and sparse cold cohorts limit generalization. Holdout sees the frozen choices.

| Retrospective observed-execution replay | Holdout AP, smoothed / selected XGBoost | Pooled 10% failure recall, smoothed / selected |
| --- | ---: | ---: |
| Paint Control | 0.4075 / 0.3704 | 41.81% / 32.11% |
| IOF/ROL | 0.6928 / 0.6511 | 18.84% / 18.09% |

Smoothed history outperformed validation-selected XGBoost on both industrial holdouts. XGBoost retains the validation-selected role. A count budget floors the execution count separately in each cycle. Failures count executions. Collapsing repeats to case-cycle changes the denominator and gives tuned XGBoost a narrow IOF/ROL advantage at 10%. AP uses sklearn average precision, Brier uses squared probability error, ECE weights ten reliability bins by count, and APFD-style uses one-based ranks in failure-bearing cycles.

The fresh DVC comparison matched both feature manifests, feature CSVs and snapshots byte-for-byte. Across 51,947 forecasts, only random forest changed at the last bits (maximum absolute differences 5.55e-16 and 3.33e-16). Every threshold decision matched. All 20 deterministic dataset scheduling reports, two synthetic cost artifacts and protocol matched by hash. Latencies were excluded from the 17,170 row comparisons. Prediction equivalence tolerance was 1e-12. Independent arithmetic on the original CSVs reproduced AP for all 14 strategy/dataset combinations and checked budget counts, detections, first ranks and APFD-style across all 17,170 rows, including case-cycle aggregation and the ten random seeds. The Brier precision observation is recorded above.

The scheduler candidate type accepts identities, probability and optional positive integer estimated cost. The evaluation adapter keeps verdicts separately and joins them after ordering. Duplicate execution IDs and invalid probabilities/costs fail validation. Count selection reserves mandatory candidates and ranks the optional remainder. Cost greedy sorts by exact probability/cost ratio. Exact Knapsack filters unaffordable candidates, divides costs by their GCD, uses descending capacities, and reconstructs from packed choice bits in reverse item order. Ties preserve the previous optimum. For n optional items and reduced capacity C, DP takes O(n(C+1)) time, O(C+1) integer cells and n byte-aligned rows of choice bits. Sorting adds O(n log n). Above one million states the implementation uses deterministic greedy with a recorded reason. Greedy guarantees feasibility, without an optimality guarantee. Infeasible mandatory sets produce a conflict. The pytest full-suite fallback and the optimizer's greedy fallback serve different purposes.

## MLOps and application boundary

The original MLflow database contains 14 historical imports and 22 adaptive-training records, including an incomplete earlier attempt. Import timestamps record ingestion. Original fit metrics come from saved M2 evidence. Live fixture fits have separate run provenance. Version loading checks the local artifact relationship, schema and hashes against registry metadata before using joblib/pyfunc. This assumes a trusted registry and filesystem. Hashes establish integrity relative to those records. The API exposes metadata and prepared scores. The CLI is the trusted model loading boundary.

In adaptive replay each cycle's four rankings precede its verdict query. Fit, calibration and comparison use ordered completed cycles through the decision cutoff. The validation reference overlaps original selection. Marginal drift is measured separately from missingness, performance and calibration. Base-2 Jensen–Shannon distance, minimum cohort and class sizes, consecutive windows and cooldowns constrain triggers. Every challenger faces the active champion and smoothed baseline on identical comparison rows with paired block-bootstrap recall and AP/Brier/ECE guardrails. Promotion takes effect in a subsequent cycle. These results are exploratory retrospective evidence.

Original validation-selected and historical-reference aliases remained v1 and v2 on both datasets. All four registered score vectors matched exactly. Primary periodic/triggered aliases were v1/v2 for Paint Control and v1/v1 for IOF/ROL. Its five lifecycle journal entries were committed, including cutoff 315 for the one replacement. Locking, pending intent, source restoration, target verification, unexpected-version conflict and rollback to a previously active version are covered by lifecycle tests. Read-only verification matched 113 original SHA-256 entries and 32 adaptive replay files.

Reviewed the system/demo, datasets/features, benchmarks, cycles, schedules/history/export, tracking/registry, lineage and eight monitoring route families. Schedule DTOs forbid extra fields and enforce finite probabilities, candidate constraints, 2,000 candidates, a 1 MiB body limit and a 200-record maximum page. Historical selection uses complete verified cohorts. Parameterized SQLite statements and transactions protect saved schedules. Artifact and report identifiers resolve through configured resources. The host guard, write-origin checks, loopback service bindings and separate MLflow availability paths were exercised. UI tests cover real responses, failure and retry states, empty monitoring, both budget modes, saved schedules, exports, charts and navigation at narrow widths. The fixture labels its deliberate failure. No industrial time saving is reported.

## Pytest overhead

The six preserved execution JSON records reproduced exactly from their phase logs. For each real repository the informed run used two pytest processes, each collecting the full cohort. The cold run used one. Both also had an earlier discovery process outside suite wall time.

| Recorded real workload, seconds | Suite wall cold → informed | Process launch through collection, summed | Setup | Call | Reporter writes |
| --- | ---: | ---: | ---: | ---: | ---: |
| ParikshakAI, 157/157 completed | 85.489 → 100.559 | 3.007 → 6.181 | 18.820 → 23.327 | 56.384 → 63.052 | 0.034 → 0.019 |
| ContextForge, 129/129 completed | 6.762 → 12.987 | 2.479 → 5.769 | 0.902 → 1.409 | 2.526 → 3.487 | 0.013 → 0.059 |

Times to collection come from the monotonic collection events relative to each invocation. Setup/call times sum actual pytest reports. Reporter writes overlap these intervals. Repeated startup and collection account for about 3.17 s and 3.29 s of the respective increases. Setup and call times also rose. Splitting sessions can reinitialize session fixtures. The logs do not isolate a particular fixture's causal cost. Reporting alone cannot account for either increase. Mode, budget, ordering and host conditions varied together. Neither real cohort contained a natural failure. These pairs do not establish CI speedup or predictive benefit.

The M8 controlled failure moved from fifth to first (0.849 s to 0.680 s). Fresh demo measurements again recorded five completed in each mode and exit 1 in both, with first failure at 0.609 s and 0.445 s. The fresh informed full suite took 1.239 s versus 0.719 s cold. ContextForge was not modified or rerun.

## Dependencies, CI and packaging

The live npm advisory query returned zero findings (258 dependency entries including optional/dev). pip-audit queried 191 installed distributions excluding the local editable project. Six returned records represent five distinct advisories. DiskCache's advisory appeared twice. orjson findings were CVE-2026-111186, CVE-2026-111189, CVE-2026-111182 and CVE-2026-120506. DiskCache was CVE-2025-69872. Both current PyPI releases matched the lock and the scanner supplied no fix versions. The DVC CPython dependencies explicitly require orjson. sqltrie 0.12.0's fallback passes a decoded string to json.load, so simply omitting the package does not provide a verified substitute. No broad dependency change was made. [orjson advisory](https://github.com/advisories/GHSA-gxwc-9pfr-x84p) · [DiskCache advisory](https://github.com/advisories/GHSA-w8v5-vhqr-4h9v)

The tracked tree and reachable Git paths contain the two raw DVC pointers. No industrial CSVs, bundles, databases or environments were found in that inventory. A pattern scan of 168 named reachable Git blobs found no private key headers, AWS access-key IDs or GitHub token patterns. This is scoped detection. Shell invocations in the integration use argument arrays, Git root validation and exact node IDs. API values use bound SQL or allowlisted resources. Model files, DVC caches, repo code and pytest plugins require operator trust. No request-facing model upload or lifecycle mutation endpoint was found.

Both workflows grant contents-read access, pin action SHAs and disable credential persistence. Reusable history writes require opted-in default-branch pushes and copy execution JSON. Cached node IDs/outcomes can be visible to repository cache readers. Local actionlint passed. Hosted Actions remains pending until publication and an actual run. Compose passed the saved upstream schema. Static review found digest-pinned base images, non-root services, loopback host ports, bounded CPU/memory, read-only root filesystems, a named state volume and an allowlisted build context. Docker CLI, daemon socket and runtime validation were unavailable. Container image inventory and runtime health remain unverified.

## Fresh-checkout and regression verification

The industrial clone passed the documented pinned fetch and five-stage DVC recipe. The generated demo clone used its own venv, frontend installation, fixture repository, MLflow store and SQLite database. Only the package caches and installed Chrome were reused. Python and npm lockfile installation succeeded. With uv offline, the startup script served readiness, an empty industrial dataset list, generated evidence and the frontend index. Playwright submitted a generated schedule to FastAPI and observed two selected and three deferred nodes. This tests operation after dependencies have been installed.

| Check | Result on this host |
| --- | --- |
| Locked Python regression | 159 passed in 50.61 s at the repository root and 159 passed in 53.51 s in the ABB-free source snapshot. Both reported 34 framework warnings. The separate CI integration smoke passed in 3.09 s. |
| Final fixed-recipe DVC run | 30.71 s in a new source snapshot using the independently fetched pinned bytes. Both datasets reproduced within tolerance. Removing a generated feature CSV from this audit copy and restoring it with DVC yielded identical bytes. Final DVC status was up to date. |
| TypeScript, ESLint, production bundle | All passed in the clean checkout. Vite build 639 ms. |
| Production demo browser suite | 2 passed in 4.8 s on final source, using fresh generated data. |
| Industrial dashboard browser suite | 11 passed in 23.4 s on final source, using original read-only benchmark inputs and a SQLite backup for schedule writes. |
| Direct loopback API smoke | Passed. Cold readiness 739.24 ms. Measured 40 samples each of dataset, metrics, cycle and scheduling requests. |
| Fixed adaptive replay after guardrail fix | Fresh isolated tracking and application databases. 26 policy windows, 21 challenger assessments. Both datasets' cohort, reference and complete result maps exactly matched the original summary. Paint Control promoted v2 at cutoff 315, effective cycle 316. Elapsed 12.96 s and 7.60 s for the two datasets. An explicit rollback restored v1 in the audit registry. |
| Docker / GitHub Actions | Compose schema passed. Actionlint passed both workflows. No Docker executable or daemon socket and no Git remote on the original checkout. Hosted CI pending. |

The initial sandbox-only npm install and industrial uv build could not reach their registries. Retrying with network access succeeded. The first Compose schema command used a venv without jsonschema. The successful check used the available host validator read-only. No host package installation was needed.

Local machine-readable results are retained under the ignored data/m9a directory. The original industrial and adaptive artifacts stay in their pre-audit locations.

## Verification commands

Commands below use the same entry points, environment, ports and inputs as the audit. In this run `offline` and `industrial` were separate checkouts under `/tmp/parikshakai-m9a.dWBx0D`. To repeat, use fresh directories. Populate the release snapshot from the same base commit plus the listed working-tree changes. The original checksum manifests and MLflow stores are operator-local evidence. The final source snapshot comprised 111 release files, including the two new files. The audit compared each working-tree file with its isolated copy.

```bash
root="$PWD"
export UV_CACHE_DIR="$root/.uv-cache" MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 DO_NOT_TRACK=1
uv sync --locked
uv run --locked pytest
uv run --locked python scripts/api-smoke.py
sha256sum -c data/m56-verification/frozen-before.sha256
sha256sum -c data/m7-verification/replay-artifacts.sha256
uv run --locked parikshakai tracking verify paintcontrol iofrol
/tmp/parikshak-actionlint.RwZ6HV/actionlint
/usr/bin/python3 -c "import json,yaml,jsonschema; jsonschema.validate(yaml.safe_load(open('compose.yaml')),json.load(open('data/m8-verification/compose-spec.json')))"
git diff --check
git remote -v
command -v docker
test -S /var/run/docker.sock
```

```bash
# In the isolated industrial checkout
export DVC_NO_ANALYTICS=1
uv sync --locked
uv run --locked parikshakai fetch paintcontrol iofrol
uv run --locked dvc repro
uv run --locked dvc status
uv run --locked python "$root/scripts/compare-frozen.py" "$root/data" data/m4-reproduction
# Cache restore check in the disposable final reproduction checkout only
mv data/m4-reproduction/features/paintcontrol/features.csv "$root/data/m9a/before-cache-check.csv"
uv run --locked dvc checkout features
cmp data/m4-reproduction/features/paintcontrol/features.csv "$root/data/m9a/before-cache-check.csv"
uv run --locked dvc status
```

```bash
# In the isolated offline checkout
npm_config_cache=/tmp/parikshak-npm-cache bash scripts/setup.sh
export UV_OFFLINE=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome
uv run --locked pytest
uv run --locked pytest -q tests/test_pytest_ci.py::test_discovery_history_and_prioritized_comprehensive_execution
uv run --locked python -m parikshakai.demo --output data/audit-demo
npm --prefix frontend run lint
npm --prefix frontend run typecheck
VITE_API_URL=http://127.0.0.1:18000/api/v1 npm --prefix frontend run build
PLAYWRIGHT_DEMO_DIR=data/audit-demo npm --prefix frontend run test:e2e
PARIKSHAK_API_PORT=18821 PARIKSHAK_UI_PORT=15821 PARIKSHAK_DEMO_DIR="$PWD/data/audit-demo" bash scripts/start.sh --demo
# From a second terminal while the script is running
curl -fsS http://127.0.0.1:18821/api/v1/health/ready
curl -fsS http://127.0.0.1:18821/api/v1/demo
curl -fsS http://127.0.0.1:18821/api/v1/datasets
curl -fsS http://127.0.0.1:15821/
```

```bash
# From the original checkout, using fresh ignored audit paths
uv run --locked python - <<'PY'
import sqlite3
with sqlite3.connect('file:data/app/schedules.db?mode=ro', uri=True) as source, sqlite3.connect('data/m9a/browser.db') as target:
    source.backup(target)
PY
PLAYWRIGHT_APP_DATABASE=data/m9a/browser.db PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm --prefix frontend run test:e2e
repeat_uri="sqlite:///$PWD/data/m9a/repeat/tracking.db"
uv run --locked parikshakai tracking --tracking-uri "$repeat_uri" import paintcontrol iofrol
uv run --locked parikshakai adaptive --namespace m9a --database data/m9a/repeat-app.db --tracking-uri "$repeat_uri" replay paintcontrol iofrol --promotion automatic --output data/m9a/replay
uv run --locked parikshakai adaptive --namespace m9a --database data/m9a/repeat-app.db --tracking-uri "$repeat_uri" lifecycle rollback paintcontrol --strategy triggered --version 1 --approve --reason "M9A isolated rollback verification"
npm --prefix frontend audit --json
uv pip freeze --exclude-editable > data/m9a/requirements.txt
uvx --from pip-audit pip-audit --disable-pip --no-deps -r data/m9a/requirements.txt --format json --output data/m9a/python-current.json
uv tree --invert --package orjson
uv tree --invert --package diskcache
```

Publication inventory comprises the existing tracked source plus the changes to README.md, ARCHITECTURE.md, PLANS.md, PROGRESS.md, src/parikshakai/pytest_ci/runner.py, src/parikshakai/monitoring/lifecycle.py, src/parikshakai/monitoring/replay.py, tests/test_pytest_ci.py and tests/test_monitoring.py, and the new scripts/compare-frozen.py and docs/FINAL_AUDIT.md. Audit logs, verification databases and model artifacts belong outside the publication inventory.
