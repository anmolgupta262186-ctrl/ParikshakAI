# Progress

## 2026-12-11 · M0 and M1 complete

The repository began with an unborn `main` branch and empty `.agents`, `.aws`, and `.codex` directories. Those directories and Git metadata were preserved. The workspace-local `.venv` uses the existing Python 3.12 interpreter.

| Environment | Observation |
| --- | --- |
| OS and CPU | Ubuntu 26.04.1 LTS, x86-64 Intel Core i5-1334U, 10 cores and 12 logical CPUs |
| Memory and disk | 14 GiB RAM, 10 GiB available at inspection, 4 GiB swap, and 172 GiB free on the 249 GiB workspace filesystem |
| Python | Host `python3` 3.14.4, isolated CPython 3.12.16, standard-library SQLite 3.54.1 |
| Tools | uv 0.13.14, Git 2.53.0, Node.js 24.22.3, npm 11.19.1, VS Code 1.148.0 |
| Docker | No executable on PATH. Docker validation is deferred to the packaging milestone. |
| Dependencies | Pytest 9.2.0 and its locked development dependencies, with `uv_build` pinned in `pyproject.toml`. Ingestion has no third-party runtime dependencies. |

## Upstream provenance

ABB Robotics Norway supplied the Paint Control and IOF/ROL historical test executions. The data accompany Helge Spieker, Arnaud Gotlieb, Dusica Marijan, and Morten Mossige, *Reinforcement Learning for Automatic Test Case Prioritization and Selection in Continuous Integration*, ISSTA 2017. [Paper and DOI](https://doi.org/10.1145/3092703.3092709) · [ATCS README at the pinned revision](https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/README.md) · [RETECS dataset notes](https://github.com/mregorova/RETECS/tree/main/DATA)

The ATCS and RETECS repositories carry an MIT license with copyright © 2017 Helge Spieker. The MIT terms require preserving the copyright and permission notices when distributing copies or substantial portions of the licensed material. The reviewed materials do not separately specify ABB data redistribution terms. This repository keeps raw and normalized dataset files local and uses pinned downloads for reproduction. [ATCS license at the pinned revision](https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/LICENSE) · [RETECS license](https://github.com/mregorova/RETECS/blob/main/LICENSE)

Only the two ABB CSVs were retrieved, from commit `85bae8b6dd58ef7d49c4c15690ba628a5187d4f7`. The source locations, measured sizes, and SHA-256 pins are in [config/abb.toml](config/abb.toml).

| Source | Bytes | SHA-256 |
| --- | ---: | --- |
| Paint Control | 13,631,061 | `cdf4c0c2bca580acaf7981f2608258cdf480ca821c88aa2eca6c2333c5c6b11a` |
| IOF/ROL | 2,417,700 | `4efd94e87d4d3dca26970db5d4a5d7b0db75e5eb0c0cc1cc2807e5ad93a627b4` |

## Measured audit

| Dataset | Published rows | Raw and accepted | Distinct test cases | CI cycles | Failed | Missing fields | Quarantined |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Paint Control | 25,594 | 25,594 | 89 | 352 | 4,956 (19.36%) | 0 | 0 |
| IOF/ROL | 30,319 | 32,260 | 1,941 | 320 | 9,289 (28.79%) | 0 | 0 |

The IOF/ROL delta of 1,941 equals the count of empty histories, exactly one per test case at first observation. The published total matches the 30,319 rows with nonempty histories. That subset has 8,460 failures (27.90%), which differs from the published 28.43%, so the available evidence does not establish the original reporting filter. All valid first observations are retained, including 829 failures. `[]` is an observed empty history.

| Dataset | Train cycles and rows | Validation cycles and rows | Holdout cycles and rows |
| --- | --- | --- | --- |
| Paint Control | 1–246, 17,659 (24.45% failed) | 247–299, 4,153 (8.19% failed) | 300–352, 3,782 (7.91% failed) |
| IOF/ROL | 1–224, 21,712 (26.67% failed) | 225–272, 6,909 (31.60% failed) | 273–320, 3,639 (36.16% failed) |

- Both files have ASCII text, semicolon delimiters, integer verdicts and JSON history entries, and timezone-naive timestamps with seconds. Neither file had duplicate execution IDs. `Name` repeats and identifies the test case. `Id` identifies a single execution within a dataset.
- Cycles were contiguous and nondecreasing in both files. `LastRun` spans 2016-01-12 to 2016-12-20 in Paint Control and 2015-02-13 to 2016-10-25 in IOF/ROL. Adjacent cycle ranges overlap or reverse by previous-run timestamps for 4 Paint Control and 51 IOF/ROL pairs. Split chronology follows `Cycle`.
- Source histories were verified newest first by exact prepend of the previous observed verdict for 25,505 of 25,505 Paint Control and 30,319 of 30,319 IOF/ROL consecutive same-case pairs. Of these pairs, 3,334 and 4,596 respectively are within the same cycle. Source histories can therefore expose outcomes from the target cycle if fed directly into a model.
- `Duration` stayed constant for every repeated test case in each dataset. The source describes an approximate runtime, but the reviewed materials do not establish its units, how it was estimated, or when the estimate became available. Observed source-unit ranges were 1,000–475,631 for Paint Control and 2,459–860,832 for IOF/ROL. The feature view excludes duration, current verdict, source history, and `LastRun`.
- Complete cycles refer to observed cohorts in the export. They do not establish that the export contains all eligible tests. Repeated executions and unknown runtime provenance limit budget-replay and production CI claims.

## Verification

- Pytest fixture suite passed all 35 cases in 0.22 s on Python 3.12.16.
- A timed two-dataset rebuild took 3.24 s with 36,748 KiB peak RSS reported by GNU time. This is an ingestion measurement on this host.
- SQLite integrity checks returned `ok` for both snapshots. The real feature view produced exactly one row per execution. Every same-case, same-cycle group had identical prior run and failure counts.
- Two builds produced byte-identical SQLite and JSON outputs on this host. Paint Control SQLite used 6,643,712 bytes and IOF/ROL SQLite used 3,141,632 bytes.
- Generated files are `data/normalized/paintcontrol.sqlite3`, `data/normalized/iofrol.sqlite3`, and `data/normalized/quality.json`. The raw inputs and outputs are Git-ignored.

## Reproduction

Run from the project root with Python 3.12 and uv. First-time dependency installation and retrieval require network access to PyPI and the pinned GitHub raw URLs.

```bash
export UV_CACHE_DIR=.uv-cache
uv sync --locked --python "$(command -v python3.12)"
uv run --locked parikshakai fetch
uv run --locked parikshakai ingest
uv run --locked parikshakai audit > data/normalized/quality.json
uv run --locked pytest -q
```

## M2 handoff

The ABB inputs and chronological feature projection are ready for history baselines and supervised probability experiments. The next milestone should keep reported results per dataset, evaluate under observed-outcome walk-forward replay, and leave the holdout isolated from fitting and tuning. A real-time scheduling benchmark still needs verified per-run costs and a candidate manifest. Training, Google dataset retrieval, frontend, DVC, MLflow, drift monitoring, and serving were outside this delivery. No commit or push was made.

## 2026-12-11 · M2 complete

Implemented only M2. The M1 normalization schema and feature view remain unchanged. New modules provide thirteen cycle-frozen historical features, seven independent per-dataset strategies, sequential CPU training, chronological probability calibration, validation-only model/threshold selection, frozen holdout evaluation, and batch prediction. No later-milestone components, Google downloads, commits or pushes were performed.

### Identity and leakage audit

Both pinned CSVs were reverified and SQLite snapshots rebuilt before training. All 57,854 executions remain accepted. The [pinned upstream README](https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/README.md) calls Id a unique execution identifier and Duration an approximated runtime; it does not define the observed Name column in its format table. Thus Name's recurring-case interpretation is supported empirically, not by an explicit upstream Name definition. It yields the published 89 / 1,941 case counts, with unique execution IDs and exact newest-first historical prepend agreement on all 25,505 / 30,319 consecutive same-case pairs. That includes 3,334 / 4,596 same-cycle pairs. This supports both recurring-case identity and execution-ID tie order within completed earlier cycles, while not independently proving semantic identity across renames or source-system changes. Durations are constant within every observed Name; units, estimation method and point-in-time availability remain unverified. No runtime feature is used.

The expanded features cross-check M1 counts and rates on every eligible execution. State is frozen before each cycle, including repeated cases. Only earlier eligible observations contribute; first-observed Paint Control source histories are not imported. Counts, unsmoothed and Beta(1,1) rates, last-3/5/10 rates, previous outcome, pass/failure streaks, cycle distances and cold-start status are documented individually in ARCHITECTURE.md. Labels, identifiers, current runtime, timestamps and source histories are excluded from model inputs. Missing history uses explicit nulls and a fixed -1 sentinel for learned estimators; logistic scaling fits train only.

### Chronological cohorts

The original whole-cycle train/validation/holdout assignments are preserved. Cold-start counts below count executions, including repeats within the first visible cycle of a case.

| Dataset | Partition | Cycles | Records | Failures | Prevalence | Cold-start records |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| paintcontrol | train | 1–246 (246) | 17,659 | 4,317 | 24.4465% | 129 |
| paintcontrol | validation | 247–299 (53) | 4,153 | 340 | 8.1869% | 11 |
| paintcontrol | holdout | 300–352 (53) | 3,782 | 299 | 7.9059% | 13 |
| iofrol | train | 1–224 (224) | 21,712 | 5,790 | 26.6673% | 2,458 |
| iofrol | validation | 225–272 (48) | 6,909 | 2,183 | 31.5965% | 180 |
| iofrol | holdout | 273–320 (48) | 3,639 | 1,316 | 36.1638% | 19 |

Validation's early half fits calibration candidates; its later half independently selects calibration, hyperparameters, classification thresholds and the model. Calibration never fits holdout or the later selection segment. Base models fit all training records once and remain fixed. Reported validation metrics refer only to the later selection segment, not the full validation partition.

| Dataset | Validation role | Cycles | Records | Failures | Prevalence | Cold starts |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| paintcontrol | validation_calibration | 247–272 | 1,962 | 227 | 11.5698% | 7 |
| paintcontrol | validation_selection | 273–299 | 2,191 | 113 | 5.1575% | 4 |
| iofrol | validation_calibration | 225–248 | 2,229 | 345 | 15.4778% | 68 |
| iofrol | validation_selection | 249–272 | 4,680 | 1,838 | 39.2735% | 112 |

### Complete model comparisons

AP is sklearn average precision, not trapezoidal PR area. Precision/recall/F1/balanced accuracy use each strategy's own maximum-F1 threshold selected on later validation. The highest threshold breaks an F1 tie. Confusion matrices are `[[TN, FP], [FN, TP]]`; Brier and ECE are lower-is-better. ECE uses ten equal-width bins; complete reliability counts, predicted means and observed rates are in the JSON reports. Train metrics in `selection.json` are descriptive fitted-model scores, not generalization estimates.

#### paintcontrol: validation selection

| Strategy | AP | ROC-AUC | Precision | Recall | F1 | Balanced accuracy | Brier | ECE | Threshold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| constant | 0.0516 | 0.5000 | 0.0516 | 1.0000 | 0.0981 | 0.5000 | 0.0861 | 0.1929 | 0.2445 |
| historical | 0.4573 | 0.8385 | 0.4062 | 0.6903 | 0.5115 | 0.8177 | 0.0751 | 0.1958 | 0.3017 |
| smoothed | 0.4458 | 0.8454 | 0.4029 | 0.7345 | 0.5204 | 0.8377 | 0.0751 | 0.1962 | 0.3007 |
| logistic | 0.6261 | 0.8718 | 0.7292 | 0.6195 | 0.6699 | 0.8035 | 0.0314 | 0.0722 | 0.2037 |
| random_forest | 0.4683 | 0.7979 | 0.9412 | 0.4248 | 0.5854 | 0.7117 | 0.0565 | 0.1313 | 0.5618 |
| xgboost_default | 0.2895 | 0.8157 | 0.3274 | 0.6460 | 0.4345 | 0.7869 | 0.0559 | 0.1040 | 0.3429 |
| xgboost_tuned | 0.6931 | 0.7834 | 0.8315 | 0.6549 | 0.7327 | 0.8238 | 0.0323 | 0.0763 | 0.2971 |

#### paintcontrol: untouched holdout at first evaluation

| Strategy | AP | ROC-AUC | Precision | Recall | F1 | Balanced accuracy | Brier | ECE | Confusion matrix |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| constant | 0.0791 | 0.5000 | 0.0791 | 1.0000 | 0.1465 | 0.5000 | 0.1002 | 0.1654 | `[[0, 3483], [0, 299]]` |
| historical | 0.4037 | 0.7373 | 0.3376 | 0.4415 | 0.3826 | 0.6836 | 0.0789 | 0.1503 | `[[3224, 259], [167, 132]]` |
| smoothed | 0.4075 | 0.7395 | 0.3342 | 0.4548 | 0.3853 | 0.6885 | 0.0796 | 0.1513 | `[[3212, 271], [163, 136]]` |
| logistic | 0.2858 | 0.6553 | 0.3314 | 0.3779 | 0.3531 | 0.6562 | 0.0678 | 0.0523 | `[[3255, 228], [186, 113]]` |
| random_forest | 0.2538 | 0.6659 | 0.7714 | 0.0903 | 0.1617 | 0.5440 | 0.0890 | 0.1278 | `[[3475, 8], [272, 27]]` |
| xgboost_default | 0.1773 | 0.6143 | 0.1266 | 0.1706 | 0.1453 | 0.5348 | 0.0903 | 0.1144 | `[[3131, 352], [248, 51]]` |
| xgboost_tuned | 0.3704 | 0.6976 | 0.4757 | 0.2943 | 0.3636 | 0.6332 | 0.0639 | 0.0450 | `[[3386, 97], [211, 88]]` |
#### iofrol: validation selection

| Strategy | AP | ROC-AUC | Precision | Recall | F1 | Balanced accuracy | Brier | ECE | Threshold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| constant | 0.3927 | 0.5000 | 0.3927 | 1.0000 | 0.5640 | 0.5000 | 0.2544 | 0.1261 | 0.2667 |
| historical | 0.5265 | 0.5332 | 0.3927 | 1.0000 | 0.5640 | 0.5000 | 0.2806 | 0.1893 | 0.0000 |
| smoothed | 0.5786 | 0.6460 | 0.4741 | 0.9157 | 0.6247 | 0.6294 | 0.2343 | 0.1251 | 0.1538 |
| logistic | 0.4920 | 0.4677 | 0.3927 | 1.0000 | 0.5640 | 0.5000 | 0.2655 | 0.1742 | 0.1503 |
| random_forest | 0.5154 | 0.5361 | 0.4207 | 0.9178 | 0.5769 | 0.5502 | 0.2580 | 0.1921 | 0.1518 |
| xgboost_default | 0.5052 | 0.5631 | 0.4164 | 0.9293 | 0.5751 | 0.5435 | 0.2908 | 0.2403 | 0.0467 |
| xgboost_tuned | 0.5849 | 0.6681 | 0.4941 | 0.7987 | 0.6105 | 0.6349 | 0.2408 | 0.1595 | 0.1432 |

#### iofrol: untouched holdout at first evaluation

| Strategy | AP | ROC-AUC | Precision | Recall | F1 | Balanced accuracy | Brier | ECE | Confusion matrix |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| constant | 0.3616 | 0.5000 | 0.3616 | 1.0000 | 0.5312 | 0.5000 | 0.2399 | 0.0950 | `[[0, 2323], [0, 1316]]` |
| historical | 0.6908 | 0.7964 | 0.3616 | 1.0000 | 0.5312 | 0.5000 | 0.1737 | 0.0448 | `[[0, 2323], [0, 1316]]` |
| smoothed | 0.6928 | 0.8006 | 0.4273 | 0.9643 | 0.5922 | 0.6160 | 0.1733 | 0.0546 | `[[622, 1701], [47, 1269]]` |
| logistic | 0.6896 | 0.7747 | 0.3616 | 1.0000 | 0.5312 | 0.5000 | 0.2105 | 0.1739 | `[[0, 2323], [0, 1316]]` |
| random_forest | 0.5934 | 0.6998 | 0.3810 | 0.9764 | 0.5481 | 0.5388 | 0.2243 | 0.1238 | `[[235, 2088], [31, 1285]]` |
| xgboost_default | 0.6240 | 0.7369 | 0.3969 | 0.9650 | 0.5624 | 0.5671 | 0.2294 | 0.1793 | `[[393, 1930], [46, 1270]]` |
| xgboost_tuned | 0.6511 | 0.7372 | 0.4192 | 0.8807 | 0.5680 | 0.5947 | 0.1923 | 0.0655 | `[[717, 1606], [157, 1159]]` |

### Selection, tuning and calibration findings

Validation selected tuned XGBoost for both datasets. This selection remains frozen even though smoothed history wins on holdout AP for both. Paint Control selected trial 1 (100 trees, depth 2, learning rate 0.05, minimum child weight 5), with validation AP 0.6931 versus logistic regression 0.6261. IOF/ROL selected trial 3 (200 trees, depth 4, learning rate 0.05, minimum child weight 10), with validation AP 0.5849 versus smoothed history 0.5786. These are observed differences without confidence intervals; the small IOF/ROL validation advantage does not establish robust superiority.

| Dataset | Trial | Trees | Depth | Learning rate | Minimum child weight | Validation AP | Fit seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| paintcontrol | 1 | 100 | 2 | 0.05 | 5 | 0.6931 | 0.1212 |
| paintcontrol | 2 | 200 | 3 | 0.05 | 5 | 0.6215 | 0.1821 |
| paintcontrol | 3 | 200 | 4 | 0.05 | 10 | 0.4818 | 0.2133 |
| paintcontrol | 4 | 100 | 3 | 0.1 | 10 | 0.5560 | 0.1124 |
| paintcontrol | 5 | 200 | 2 | 0.1 | 5 | 0.5525 | 0.1576 |
| iofrol | 1 | 100 | 2 | 0.05 | 5 | 0.4903 | 0.1526 |
| iofrol | 2 | 200 | 3 | 0.05 | 5 | 0.4998 | 0.1942 |
| iofrol | 3 | 200 | 4 | 0.05 | 10 | 0.5849 | 0.2382 |
| iofrol | 4 | 100 | 3 | 0.1 | 10 | 0.5075 | 0.1239 |
| iofrol | 5 | 200 | 2 | 0.1 | 5 | 0.5017 | 0.1466 |

There were exactly five sequential tuning trials per dataset, plus the separately benchmarked default XGBoost. No holdout-driven retraining, tuning or threshold changes occurred. The selected thresholds are 0.2970563739277613 (Paint Control) and 0.14319562911987305 (IOF/ROL). Constant-baseline maximum-F1 thresholds classify every record as a failure; IOF/ROL historical rate selected threshold 0 and likewise classifies all holdout records as failures. These results reflect the declared validation objective, not hidden threshold overrides.

A regularized sigmoid of clipped probability logits is fit on early validation and accepted only with positive slope and at least 0.001 Brier improvement on late validation. Baselines preserve their defined probabilities. Calibration results for every learned model:

| Dataset | Strategy | Raw selection Brier | Candidate selection Brier | Accepted |
| --- | --- | ---: | ---: | --- |
| paintcontrol | logistic | 0.2589 | 0.0314 | yes |
| paintcontrol | random_forest | 0.1612 | 0.0565 | yes |
| paintcontrol | xgboost_default | 0.1247 | 0.0559 | yes |
| paintcontrol | xgboost_tuned | 0.0476 | 0.0323 | yes |
| iofrol | logistic | 0.2655 | 0.2961 | no |
| iofrol | random_forest | 0.2580 | 0.2981 | no |
| iofrol | xgboost_default | 0.2967 | 0.2908 | yes |
| iofrol | xgboost_tuned | 0.2408 | 0.2728 | no |

Paint Control's selected model improves validation Brier from 0.0476 to 0.0323 after calibration; holdout Brier is 0.0639 and ECE 0.0450. The selected IOF/ROL model rejects calibration (0.2408 raw versus 0.2728 candidate validation Brier); holdout Brier is 0.1923 and ECE 0.0655. IOF/ROL prevalence changes from 15.48% in calibration to 39.27% in selection, illustrating calibration transfer risk. Reliability errors remain: on selected Paint Control holdout, the 0.4–0.5 probability bin observes 95.24% failures in only 21 records; on selected IOF/ROL holdout, the 0.3–0.4 bin predicts about 0.349 but observes about 0.497 in 579 records. Global Brier/ECE do not certify calibration in sparse subgroups.

### Cold-start and established holdout cohorts

These selected-model subgroup metrics are descriptive. Every cold-start record has the same 13-feature vector; none of the models can distinguish new case identities. Both cold cohorts are too small for strong conclusions. All seven strategies have subgroup reports in `holdout_report.json`.

| Dataset | Cohort | Records | Failures | AP | ROC-AUC | Precision | Recall | F1 | Brier | ECE |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| paintcontrol | cold_start | 13 | 4 | 0.3077 | 0.5000 | 0.0000 | 0.0000 | 0.0000 | 0.2456 | 0.1805 |
| paintcontrol | established | 3769 | 295 | 0.3716 | 0.6958 | 0.4757 | 0.2983 | 0.3667 | 0.0633 | 0.0445 |
| iofrol | cold_start | 19 | 12 | 0.6316 | 0.5000 | 0.6316 | 1.0000 | 0.7742 | 0.2727 | 0.2000 |
| iofrol | established | 3620 | 1304 | 0.6507 | 0.7370 | 0.4177 | 0.8796 | 0.5664 | 0.1919 | 0.0669 |

### Training, inference and memory measurements

All figures below were measured on this host, using the locked project environment. Fit time includes pipeline fitting and thread-pool inspection. Calibration time includes the calibration candidate and its validation check. Inference is the median of five warm whole-holdout-batch calls (3,782 Paint Control / 3,639 IOF/ROL records), including preprocessing, probability calibration and thread-limit context overhead, excluding loading, feature generation and I/O. Model size is compressed `bundle.joblib` bytes, including preprocessing and metadata; JSON/CSV sidecars are additional. Sampled RSS is total process resident memory sampled every 10 ms during fit, not incremental model allocation.

| Dataset | Strategy | Fit seconds | Calibration seconds | Holdout batch ms | Bundle bytes | Sampled fit peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| paintcontrol | constant | 0.0129 | 0.0079 | 1.312 | 1,734 | 169.83 |
| paintcontrol | historical | 0.0037 | 0.0077 | 1.401 | 1,962 | 172.43 |
| paintcontrol | smoothed | 0.0036 | 0.0076 | 1.483 | 1,977 | 172.44 |
| paintcontrol | logistic | 1.9724 | 0.9951 | 3.344 | 3,418 | 176.85 |
| paintcontrol | random_forest | 1.8064 | 1.1659 | 83.242 | 7,380,733 | 204.97 |
| paintcontrol | xgboost_default | 0.1813 | 1.0210 | 8.771 | 116,463 | 210.63 |
| paintcontrol | xgboost_tuned | 0.1212 | 0.0384 | 7.764 | 18,845 | 207.73 |
| iofrol | constant | 0.0034 | 0.0116 | 1.392 | 1,721 | 227.37 |
| iofrol | historical | 0.0033 | 0.0125 | 1.530 | 1,940 | 227.37 |
| iofrol | smoothed | 0.0041 | 0.0141 | 1.356 | 1,995 | 227.37 |
| iofrol | logistic | 0.1900 | 0.0320 | 3.203 | 3,263 | 230.83 |
| iofrol | random_forest | 2.1833 | 0.2538 | 105.898 | 8,321,290 | 241.13 |
| iofrol | xgboost_default | 0.2015 | 0.1059 | 8.331 | 115,086 | 242.95 |
| iofrol | xgboost_tuned | 0.2382 | 0.0530 | 9.362 | 79,955 | 242.99 |

paintcontrol total five-trial XGBoost search fit time: 0.7866 seconds; the table reports only the winning trial's fit time.

iofrol total five-trial XGBoost search fit time: 0.8554 seconds; the table reports only the winning trial's fit time.

The complete two-dataset training command took **20.27 s wall time**, **47.06 s user CPU**, **2.01 s system CPU**, with **247,696 KiB peak RSS** from GNU time. The separate evaluation command took **5.74 s**, **247,804 KiB peak RSS**. These include startup, feature construction/verification and artifact writing in addition to model work. Full resource logs are `data/m2/training_resources.txt` and `data/m2/evaluation_resources.txt`.

All four environment variables (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS`) were set to 4 before numerical imports. Effective fit pools recorded by threadpoolctl: NumPy and SciPy OpenBLAS each 1; XGBoost/scikit-learn OpenMP pools 4 for XGBoost fits and 1 for other fits. Random forest uses `n_jobs=4` outer workers; native pools remain 1 to avoid nesting. Logistic lbfgs uses native limit 1 even though n_jobs is configured as 4. Every actual estimator fit and tuning trial reported pools no larger than 4. Models and trials ran sequentially; there was no GPU or nested experiment parallelism.

Locked ML versions: `joblib==1.6.0`, `numpy==2.5.5`, `scikit-learn==1.7.2`, `threadpoolctl==3.8.0`, `xgboost-cpu==3.4.1`. Python remains 3.12.16. Only project uv dependencies changed; host packages were untouched. SciPy and cloudpickle are transitive dependencies.


### Verification and artifact inventory

- Baseline suite: 35 passed in 0.18 s before implementation. Final `uv sync --locked` succeeded and `uv run --locked pytest` passed **54 tests in 10.78 s** on Python 3.12.16 (all 35 existing tests plus 19 new cases).
- Independent fixtures cover current/future/same-cycle label perturbations, cycle-freeze semantics, rolling windows, streaks, missing history, cold starts, split disjointness, training-only scaling, chronological calibration fitting, exclusion of holdout from selection inputs, all seven strategy artifacts, no-refit evaluation, bundle/input fingerprint mismatch, prediction round trips, metric edge cases and the tuning limit. A fresh subprocess verifies thread environment setup before numerical imports.
- Both real feature exports cross-check M1 counts/rates for every row. Both real training/evaluation workflows completed successfully. Batch prediction CLI scored 25,594 and 32,260 rows and exactly reproduced each selected model's exported holdout probabilities (maximum absolute difference 0.0 for both datasets). Full-snapshot predictions include train/validation rows and must not be mistaken for out-of-sample evaluation.
- Holdout benchmark exports contain 26,474 Paint Control rows (7 × 3,782) and 25,473 IOF/ROL rows (7 × 3,639). Every strategy has one probability per unique holdout execution, matching cycle/case/label IDs. All probabilities are finite and within [0,1]. Frozen bundle hashes and effective thread caps were verified. `data/m2/artifact_verification.json` records counts and frozen selection hashes.
- Generated data, serialized models and experiment reports remain Git-ignored. `git diff --check` passed. No commit or push was made.

| Dataset | Run ID | Frozen selected bundle | Primary benchmark reports |
| --- | --- | --- | --- |
| paintcontrol | `ccc87982c75269b5` | `data/m2/paintcontrol/xgboost_tuned/bundle.joblib` | `data/m2/paintcontrol/holdout_report.json`, `holdout_metrics.csv`, `holdout_predictions.csv` |
| iofrol | `7b4c7c922daf00ca` | `data/m2/iofrol/xgboost_tuned/bundle.joblib` | `data/m2/iofrol/holdout_report.json`, `holdout_metrics.csv`, `holdout_predictions.csv` |

Each dataset directory also contains `features.csv`, `feature_manifest.json`, `selection.json`, `validation_metrics.csv` and batch `predictions.csv`. Every strategy subdirectory contains `bundle.joblib`, `metadata.json`, `holdout_metrics.json` and `holdout_predictions.csv`. Source and snapshot fingerprints, ordered schema, model version, package versions, training configuration, split boundaries and validation metrics are in bundle metadata; final evaluation metrics are immutable-model sidecars. Only trusted local joblib bundles should be loaded.

### Exact reproduction commands

From the repository root, use a fresh output directory for a new training run. The delivered run is `data/m2`; the commands below deliberately use `data/m2-reproduction` because frozen decisions cannot be overwritten by `train`. Downloading pinned sources is unnecessary if the local verified files are present. No Google data is fetched.

```bash
export UV_CACHE_DIR=.uv-cache
uv sync --locked
uv run --locked pytest
uv run --locked parikshakai fetch
uv run --locked parikshakai ingest
uv run --locked parikshakai features --output data/m2-reproduction
/usr/bin/time -v -o data/m2-reproduction/training_resources.txt uv run --locked parikshakai train --output data/m2-reproduction --max-trials 5
/usr/bin/time -v -o data/m2-reproduction/evaluation_resources.txt uv run --locked parikshakai evaluate --output data/m2-reproduction
uv run --locked parikshakai predict --bundle data/m2-reproduction/paintcontrol/xgboost_tuned/bundle.joblib --features data/m2-reproduction/paintcontrol/features.csv --output data/m2-reproduction/paintcontrol/predictions.csv
uv run --locked parikshakai predict --bundle data/m2-reproduction/iofrol/xgboost_tuned/bundle.joblib --features data/m2-reproduction/iofrol/features.csv --output data/m2-reproduction/iofrol/predictions.csv
```

The executed production commands used the default `data/m2` output, five trials, and the same frozen protocol. `uv sync --locked`, `uv run --locked pytest`, `parikshakai ingest`, `features`, `train`, `evaluate` and both `predict` commands were executed. Numerical reproducibility is supported by seed 42, the lock, input/snapshot/feature hashes, deterministic cycle order and saved decisions. No second full tuning search was run: the five-trial-per-dataset limit was respected. Timing, RSS, serialized bytes across platforms and last-bit floating-point results should not be assumed invariant across machines or package changes.

### Limitations at the M2 handoff

M2 delivered seven holdout probability exports per dataset for downstream ranking comparisons. Smoothed history outperforms the frozen selected models on holdout AP (0.4075 vs 0.3704 Paint Control; 0.6928 vs 0.6511 IOF/ROL). The selected Paint Control model has better holdout Brier than smoothed history (0.0639 vs 0.0796), while smoothed history also wins Brier on IOF/ROL (0.1733 vs 0.1923). Ranking, calibration and thresholded classification can favor different models.

Observed cohorts assume full earlier-cycle feedback; a selective scheduler must rebuild features from its actual observed results. Candidate manifests, repeat/retry intent, verified cost units and pre-execution costs are missing. Therefore these artifacts support retrospective observed-cohort ranking benchmarks, not claims about real CI runtime savings or policy coverage. The already observed M2 holdout cannot become a fresh model-selection set. There is one chronological holdout per dataset, no multi-seed or cycle-bootstrap uncertainty analysis, and cold cohorts are tiny. Validation model/calibration/threshold choices share the later selection segment; holdout is the independent final test. Calibration and thresholds transfer imperfectly under prevalence changes. Runtime scheduling, MLflow/DVC, Evidently, FastAPI, frontend, Docker and GitHub Actions remain deferred pending explicit direction.

## 2026-12-11 · M3 complete

M3 adds a label-free scheduling package and two CLI commands. Selection and ordering are independent. The scheduler supports seeded random, descending failure probability (including raw history, smoothed history and all frozen learned strategies), a probability heap, shortest estimated duration, probability-to-cost greedy selection, and exact 0/1 Knapsack with a recorded fallback. Mandatory candidates consume budget first. Infeasible mandatory requirements return an explicit conflict. Every schedule includes deferred candidates for later comprehensive validation.

### Artifact and protocol verification

| ABB dataset | Holdout cycles | Executions | Failing executions | Prediction rows | Frozen run |
| --- | --- | ---: | ---: | ---: | --- |
| Paint Control | 300–352 (53) | 3,782 | 299 | 26,474 | `ccc87982c75269b5` |
| IOF/ROL | 273–320 (48) | 3,639 | 1,316 | 25,473 | `7b4c7c922daf00ca` |

Both sets passed pinned source, snapshot, feature, selection and bundle fingerprint checks. All seven strategies covered exactly the same execution IDs and cycles within each dataset. Every recurring case identity and actual verdict matched SQLite, and all probabilities were present, finite and within [0, 1]. The combined exports matched all seven per-strategy files. Cold starts numbered 13 and 19 executions, respectively. Their fallback probabilities remained the frozen training prevalence for raw history and 0.5 for smoothed history. M2 did not originally pin prediction CSV digests. M3 records the hashes it consumed and verifies their consistency across M2 exports. Both validation-selected tuned XGBoost bundles remained frozen.

This is **retrospective observed-execution replay**. The replay uses observed records in each chronological holdout cycle. Complete eligible candidate manifests are unavailable. The frozen forecasts assume full outcome feedback from completed earlier observed cycles, which a selective CI policy may lack. Each failing execution is an evaluation event. The export cannot identify distinct underlying defects.

### Count-budget results

Each cycle's budget is floored to a whole execution. At 10%, 20%, 30%, 50% and 100%, every strategy selected 358, 738, 1,110, 1,879 and 3,782 records in Paint Control, and 348, 714, 1,071, 1,806 and 3,639 in IOF/ROL. All positive budgets were fully used. Probability ties use ascending numeric execution ID. Random shuffles that same canonical ID list each cycle with seeds 0–9.

| Dataset | Strategy | 10% | 20% | 30% | 50% | 100% | Macro APFD-style | Mean first-failure rank |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Paint Control | Random mean | 9.30% | 19.80% | 29.70% | 49.77% | 100% | 0.4985 | 17.54 |
| Paint Control | Constant | 16.39% | 23.08% | 30.10% | 46.82% | 100% | 0.4801 | 28.10 |
| Paint Control | Historical | 40.80% | 53.51% | 64.55% | 78.60% | 100% | 0.8397 | 2.78 |
| Paint Control | Smoothed history | 41.81% | 54.18% | 64.55% | 78.60% | 100% | 0.8445 | 2.78 |
| Paint Control | Logistic regression | 29.10% | 43.81% | 51.84% | 67.89% | 100% | 0.6897 | 13.51 |
| Paint Control | Random forest | 26.42% | 32.78% | 41.14% | 53.85% | 100% | 0.5386 | 22.61 |
| Paint Control | Default XGBoost | 22.41% | 32.78% | 41.47% | 56.19% | 100% | 0.5720 | 21.44 |
| Paint Control | Tuned XGBoost | 32.11% | 42.81% | 48.49% | 58.19% | 100% | 0.6859 | 13.51 |
| IOF/ROL | Random mean | 9.47% | 19.38% | 28.81% | 48.53% | 100% | 0.5002 | 4.79 |
| IOF/ROL | Constant | 17.02% | 26.37% | 33.36% | 55.78% | 100% | 0.5200 | 5.42 |
| IOF/ROL | Historical | 18.47% | 32.60% | 44.45% | 66.19% | 100% | 0.6303 | 2.53 |
| IOF/ROL | Smoothed history | 18.84% | 33.21% | 45.14% | 67.33% | 100% | 0.6339 | 2.53 |
| IOF/ROL | Logistic regression | 18.69% | 31.61% | 43.39% | 63.45% | 100% | 0.6421 | 2.53 |
| IOF/ROL | Random forest | 17.25% | 30.24% | 41.57% | 62.99% | 100% | 0.6128 | 2.61 |
| IOF/ROL | Default XGBoost | 17.63% | 33.13% | 44.07% | 64.29% | 100% | 0.6084 | 3.68 |
| IOF/ROL | Tuned XGBoost | 18.09% | 31.23% | 42.40% | 63.75% | 100% | 0.6319 | 2.47 |

The budget columns are pooled failure recall. Cycle-macro numbers are in the dataset summaries and curve exports. Recall and ranking metrics exclude the 12 Paint Control and 10 IOF/ROL zero-failure cycles, whose selections still contribute to pooled precision. Precision excludes zero selections from macro averages. Utilization excludes zero-capacity cycles from its macro average. First-failure rank is one-based over the full ranking, with a separate per-budget field for observed first-failure rank within that prefix.

At 10%, smoothed history detected 125 of 299 failures versus 96 for tuned XGBoost in Paint Control. Pooled precision was 34.92% versus 26.82% and macro recall was 65.50% versus 52.36%. In IOF/ROL, it detected 248 of 1,316 failures versus 238, with 71.26% versus 68.39% pooled precision and 25.04% versus 23.26% macro recall. Relative to smoothed history, tuned XGBoost's pooled recall at 10% was down **9.70 percentage points (23.20% relative)** in Paint Control and **0.76 points (4.03% relative)** in IOF/ROL. At 50%, those gaps were **20.40 points (25.96% relative)** and **3.57 points (5.30% relative)**. Smoothed history led pooled partial-budget recall on both datasets, tying raw history at 30% and 50% in Paint Control. IOF/ROL logistic regression led APFD-style, and tuned XGBoost had the lowest mean first-failure rank.

Across random seeds, 10% pooled recall ranged from 7.36% to 11.37% on Paint Control (sample SD 1.32 points) and 8.28% to 10.56% on IOF/ROL (SD 0.77 points). At 50%, those ranges were 47.83%–53.51% (SD 1.80 points) and 47.57%–49.92% (SD 0.82 points). APFD-style seed SDs were 0.0301 and 0.0118. These describe seed variability for this holdout. Per-seed results and other budgets are in `random_seed_results.csv` and `random_variability.csv`.

### Repeated-case sensitivity and runtime feasibility

| Dataset | Distinct holdout cases | Cycles with repeats | Repeated case-cycle groups | Extra executions | Mixed-verdict groups | Case-cycle candidates | Failing case-cycles |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Paint Control | 86 | 27 | 147 | 243 | 19 | 3,539 | 225 |
| IOF/ROL | 1,468 | 22 | 553 | 766 | 369 | 2,873 | 923 |

Repeated groups contained up to 15 Paint Control and 4 IOF/ROL executions. Every strategy assigned the same probability to executions of the same case within a cycle. The sensitivity analysis uses the smallest execution ID as the case representative, with any observed failure marking that case-cycle as failing. At 10%, pooled case-cycle recall for smoothed history and tuned XGBoost was 28.00% and 26.22% in Paint Control, and 17.55% and 17.66% in IOF/ROL. At 50%, it was 71.56% and 56.00%, and 66.74% and 62.08%, respectively. A case marked failing by a later repeat may still pass on its representative observed execution.

A candidate estimate using the median duration from its most recent strictly earlier eligible cycle covered 3,769 of 3,782 Paint Control executions (99.66%) and 3,620 of 3,639 IOF/ROL executions (99.48%). It reproduced every covered export value. Duration was constant across observations for all 89 and 1,941 cases, respectively, across the eligible snapshots. The field is described as an approximate per-case runtime. Units, estimation windows, and actual availability at the pre-cycle cutoff remain unverified. Earlier exported values therefore establish coverage and persistence of the field. Industrial cost replay, APFDc and CI wall-clock savings remain unmeasured. [Pinned ABB export documentation](https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/README.md)

### Scheduler latency and synthetic optimization

ABB timing measures ranking plus taking a count-budget prefix from prepared candidates. It excludes artifact loading, inference and metric evaluation. Across strategies and budgets, Paint Control median latency ranged from 0.0174 to 0.0383 ms and p95 from 0.0282 to 0.0500 ms. IOF/ROL medians ranged from 0.0081 to 0.0215 ms and p95 from 0.0821 to 0.1718 ms. The complete two-dataset command, including input validation, artifact writing and synthetic timings, took 14.36 s wall time with 46,452 KiB peak RSS.

The following **synthetic** timings are medians of 21 warm timed repetitions, in milliseconds. Candidate and estimate generation is excluded. The complete export also includes p95 and the requested and executed methods.

| Synthetic candidates | Probability sort | Heap | Shortest | Count selection | Greedy cost selection | Knapsack request |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 0.023 | 0.041 | 0.024 | 0.052 | 0.581 | 7.182 exact |
| 1,000 | 0.346 | 0.585 | 0.343 | 0.551 | 8.081 | 8.146 fallback |
| 5,000 | 2.349 | 3.872 | 2.050 | 3.727 | 51.213 | 51.061 fallback |
| 10,000 | 5.312 | 9.495 | 4.531 | 7.990 | 112.236 | 111.914 fallback |

The separate synthetic cost fixture has a budget of five arbitrary units and one mandatory item. Exact Knapsack selected executions 2, 3 and 4, using all five units for an objective of 1.20 expected failing executions, matching brute force. Ratio greedy and forced fallback selected 1 and 4, using four units for an objective of 1.00. The test suite compared exact results with exhaustive subset enumeration on 120 seeded small problems, including mandatory requirements, equal values, empty selections and deterministic reconstruction. A separate oversized fixture exercised the default state limit and matched the explicit greedy result.

### Verification, artifacts and reproduction

- The locked Python 3.12 environment passed **98 tests in 10.50 s**, including all 54 existing M0–M2 tests. An independent calculation checked all 17,170 exported cycle/strategy/budget rows against the two frozen prediction files. M3 adds no dependencies.
- Under `data/m3/{paintcontrol,iofrol}/`, the outputs are `per_cycle.csv`, `dataset_summary.json`, `budget_recall_curves.csv`, `apfd_style.csv`, `first_failure_rank.csv`, `random_seed_results.csv`, `random_variability.csv`, `scheduler_latency.csv`, `repeated_case_groups.csv`, `test_case_sensitivity.csv`, `historical_comparisons.csv`, `runtime_feasibility.json`, and `fingerprints.json`. The root contains `protocol.json`.
- The separate `data/m3/synthetic/` directory contains `scheduler_performance.csv`, `cost_candidates.csv`, `cost_validation.json` and the CLI-generated `example_schedule.json`. Generated artifacts stay Git-ignored.

The following commands use the existing local pinned raw ABB files, SQLite snapshots and frozen `data/m2` predictions. Use a fresh output directory. The delivered command used `data/m3`, which now exists.

```bash
export UV_CACHE_DIR=.uv-cache
uv sync --locked
uv run --locked pytest
/usr/bin/time -f 'wall=%e s; user=%U s; system=%S s; peak RSS=%M KiB' uv run --locked parikshakai benchmark paintcontrol iofrol --m2 data/m2 --output data/m3-reproduction
uv run --locked parikshakai schedule --candidates data/m3-reproduction/synthetic/cost_candidates.csv --cost-budget 5 --mandatory 4 --order shortest --output data/m3-reproduction/synthetic/example_schedule.json
```

M3 is ready to hand off the scheduler, its input/output contract and frozen retrospective baselines to M4. Prospective claims require timestamped eligible-candidate manifests, repeat/retry metadata, verified pre-execution cost telemetry and evaluation under selective feedback. Serving, UI, drift and lifecycle tooling, packaging and GitHub Actions are outside this milestone. No model was retrained or tuned, no Google data was downloaded, and no commit or push was made.

## 2026-12-11 · M4 complete

M4 adds local experiment tracking, a model registry, and DVC reproduction. The locked Python 3.12.16 environment added MLflow **3.18.1** and DVC **3.67.1**. The comparison used the prior model stack with NumPy 2.5.5, scikit-learn 1.7.2, XGBoost CPU 3.4.1, joblib 1.6.0 and threadpoolctl 3.8.0. The localhost stack includes pandas 3.1.2 and SQLAlchemy 2.1.10. PyPI DNS resolution failed in this session, so installation used a temporary loopback tunnel for TLS-verified PyPI HTTPS downloads. The resolved package URLs in `uv.lock` use standard PyPI hosts.

### MLflow measurements

| Dataset experiment | ID | Historical strategy runs | Model name | Validation selection | Historical reference |
| --- | ---: | ---: | --- | --- | --- |
| ABB Paint Control | 1 | 7 | `parikshakai-paintcontrol` | v1 tuned XGBoost, `validation-selected` | v2 smoothed history, `historical-reference` |
| ABB IOF/ROL | 2 | 7 | `parikshakai-iofrol` | v1 tuned XGBoost, `validation-selected` | v2 smoothed history, `historical-reference` |

All 14 runs are labeled `historical-import` and link to their original M2 run ID. MLflow's built-in Default experiment is empty. Each run contains 39–57 parameters and 239–240 numeric metrics. Parameters cover the available estimator settings, seed, thread cap, ordered feature schema, dataset and feature fingerprints, chronological cohorts, calibration configuration and model size. Metrics cover validation selection, descriptive training, holdout and cold-start/established cohorts, measured fit and inference resources, and execution and case-cycle scheduling replay. Artifacts include the serialized bundle, original selection and evaluation reports, holdout prediction CSVs, SHA-256 manifest, source and feature lineage, and M3 benchmark summary, timing and fingerprint files. Run creation times reflect the imports. Fit and inference timings come from the preserved M2 reports.

The first import and registration took **6.41 s** wall time and **369,920 KiB** peak RSS. The same command through the localhost API took **4.88 s** and returned the same run IDs and aliases. The UI root and registry search endpoint both responded HTTP 200. End-to-end registry verification through the server took **3.81 s**.

| Dataset | Frozen holdout records per alias | Alias predictions verified | Maximum absolute difference | Absolute tolerance |
| --- | ---: | ---: | ---: | ---: |
| Paint Control | 3,782 | 7,564 | 0 | `1e-12` |
| IOF/ROL | 3,639 | 7,278 | 0 | `1e-12` |

The seven live runs created in a separate temporary SQLite store used an independent fixture of 160 records across 20 cycles, one XGBoost trial, and a 32-record holdout. The fixture workflow took **2.05 s** in the full test suite, including ingestion, training, evaluation, recording and fixture replay. Evaluation attached to the same seven run IDs. The primary ABB store contains only the 14 historical imports.

### DVC stages and results

| Stage | Principal inputs | Output under `data/m4-reproduction/` |
| --- | --- | --- |
| `ingest` | Pinned raw CSVs and split policy | `normalized/` |
| `features` | Verified sources and normalized snapshots | `features/` |
| `train` | Snapshots, feature manifests, and recorded M2 XGBoost recipe | `training/` |
| `evaluate` | Frozen selections and bundles, source snapshots, and features | `evaluation/` |
| `benchmark` | Verified sources, features, frozen bundles and holdout exports | `scheduling/` |

All five stages completed in **23.34 s** wall time with **333,792 KiB** peak RSS. DVC produced a lock with the raw pointers, dependency hashes, captured parameters and output digests. Both snapshots and both feature exports and manifests were byte-identical to their M2 inputs. Training used one fixed tuned XGBoost configuration per dataset and zero search trials. The later-validation choices and both selected bundles' thresholds reproduced. The reported estimator training times summed to 1.927 s for Paint Control and 1.117 s for IOF/ROL. Effective fit pools stayed at or below four threads and BLAS stayed at one.

| Dataset | Reproduction run | Holdout scores | Changed probabilities | Maximum absolute difference | Non-timing cycle rows matched |
| --- | --- | ---: | ---: | ---: | ---: |
| Paint Control | `3605e751b0fbb0bf` | 26,474 | 1,812 | `4.440892098500626e-16` | 9,010 |
| IOF/ROL | `2da1028bd34aa571` | 25,473 | 931 | `3.3306690738754696e-16` | 8,160 |

Only random forest reproduced with last-bit differences. All 51,947 execution-level identities, verdicts, cold-start flags and threshold decisions matched. Validation and holdout metrics, calibration values, and cohort metrics matched at an absolute tolerance of `1e-12`. The 20 deterministic dataset scheduling reports, both deterministic synthetic cost artifacts and the benchmark protocol matched byte-for-byte. The 17,170 combined cycle rows matched after excluding measured latency columns. Training, inference and scheduler timings, RSS, artifact digests and serialized bytes were recorded per execution.

Temporarily moving the reproduced Paint Control feature CSV made DVC flag the feature output and the dependencies of train, evaluate and benchmark. `dvc checkout features` restored the file with an identical SHA-256. `dvc status` returned up to date, and the next `dvc repro` skipped all five stages. Both cached raw CSVs also matched their pinned SHA-256 values. Checksums across 111 files confirmed that the original raw, normalized, M2 and M3 artifacts were preserved.

DVC initialized its working metadata. Its automatic Git staging step encountered the read-only workspace Git metadata. The resulting repository was verified in Git mode with auto-staging disabled. The Git index remained clean. DVC records raw MD5 cache pointers in `data/raw/*.csv.dvc`. The application independently verifies SHA-256, byte sizes and pinned revision from `config/abb.toml`. The feature manifest and evaluation and scheduling fingerprints link downstream bytes to those inputs. The reviewed materials identify ABB Robotics Norway as the data provider and contain an MIT notice in upstream project materials. Separate terms for ABB dataset redistribution have not been established. The raw data, models, databases and caches remain local under Git ignore rules, and DVC has no remote. [Pinned dataset documentation](https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/README.md) · [RETECS license](https://github.com/mregorova/RETECS/blob/main/LICENSE)

### Exact commands

Run from the repository root. The existing `data/m2/`, `data/m3/` and normalized snapshots are the sources for the historical import. The first terminal initializes, imports, and starts the server. Open [the local MLflow UI](http://127.0.0.1:5000/) while that command is running.

```bash
export UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1
uv sync --locked
uv run --locked parikshakai tracking init
uv run --locked parikshakai tracking import
store_uri="sqlite:///$PWD/data/mlflow/tracking.db"
uv run --locked mlflow server --host 127.0.0.1 --port 5000 --workers 1 \
  --backend-store-uri "$store_uri" --registry-store-uri "$store_uri" \
  --default-artifact-root "file://$PWD/data/mlflow/artifacts" --no-serve-artifacts \
  > data/mlflow/server.log 2>&1
```

Run the alias verification in another terminal.

```bash
export UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1
uv run --locked parikshakai tracking --tracking-uri http://127.0.0.1:5000 verify
```

DVC reproduction accepts the already pinned raw files. The fetch command verifies local files and retrieves only missing pinned ABB files. DVC can also restore the raw files from an existing local cache with `dvc checkout data/raw/paintcontrol.csv.dvc data/raw/iofrol.csv.dvc`.

```bash
export UV_CACHE_DIR=.uv-cache DVC_NO_ANALYTICS=1
uv sync --locked
uv run --locked parikshakai fetch paintcontrol iofrol
uv run --locked dvc add --no-relink data/raw/paintcontrol.csv data/raw/iofrol.csv
uv run --locked dvc dag
uv run --locked dvc repro
uv run --locked dvc status
uv run --locked pytest
```

To recompute all five stages in the same reproduction paths, run `uv run --locked dvc repro --force --no-run-cache` with the same environment. To restore generated outputs from local cache, use `uv run --locked dvc checkout`. The measurement logs and comparison report for this workspace are in `data/m4-verification/`.

### Verification, changes and handoff

- `uv sync --locked` succeeded. The full suite passed **106 tests in 13.11 s**, including the original 98. The two dependency warnings concerned SQLAlchemy's deprecated relationship loader and MLflow's recommendation for a pyfunc input example. The adapter's explicit signature and full holdout were exercised in tests.
- Created `src/parikshakai/tracking.py`, `src/parikshakai/registry.py`, `tests/test_tracking.py`, `config/m4-reproduction.toml`, `dvc.yaml`, `dvc.lock`, `.dvc/config`, `.dvc/.gitignore`, `.dvcignore` and both `data/raw/*.csv.dvc` pointers.
- Updated `src/parikshakai/cli.py`, `experiments.py`, `features.py`, `m3_inputs.py`, `replay.py`, `pyproject.toml`, `uv.lock`, `.gitignore`, `SPEC.md`, `ARCHITECTURE.md`, `PLANS.md` and this progress log.
- M5 can consume experiment, metric, model version, alias, prediction and lineage reads through `TrackingStore`. The aliases describe frozen offline roles. The existing ABB limitations on candidate coverage, verified runtime and selective feedback still apply. The local SQLite store and local file artifacts assume same-host clients. The pyfunc adapter requires the locked project environment and trusted local bundles. No commit, push or upload was performed.

## 2026-12-11 · M5 complete

M5 exposes the frozen ABB benchmarks, label-free scheduling, retrospective evaluation, read-only TrackingStore metadata and recorded DVC lineage through FastAPI. The application stores saved schedule requests and results in its own SQLite database. The M2 and M3 inputs, registered roles, and benchmark protocol are unchanged.

- `UV_CACHE_DIR=.uv-cache UV_OFFLINE=1 uv sync --locked` succeeded in Python 3.12.16. FastAPI 0.167.0, Uvicorn 0.56.0, Pydantic and PyYAML were already in the M4 dependency graph and now have direct declarations.
- `UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 uv run --locked pytest --tb=short` passed **125 tests in 28.12 s** with the same two dependency warning types as M4. The 19 API cases use a seven-row independent data fixture and temporary SQLite stores.
- `UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 uv run --locked python scripts/api-smoke.py` started Uvicorn on an ephemeral loopback port. It verified replay, custom cost scheduling, infeasible mandatory requirements, saved result retrieval, CSV download, deletion, 14 historical MLflow runs, four versions, alias resolution and five recorded pipeline stages. The session sandbox required socket permission for both the HTTP smoke and the ASGI test thread wakeups.
- SHA-256 verification matched all **113 files** captured across raw inputs and pointers, normalized snapshots, and M2/M3 outputs. `dvc status` reports modified `src/parikshakai` and `uv.lock` dependencies for each stage. The M4 lock and reproduction outputs were retained and the pipeline was not rerun.

Warm sequential timings in milliseconds across 40 samples per operation. Loopback round-trip includes creating a connection, request and response serialization, reading and parsing the response, and the service work. Direct scheduler timings use prepared candidate objects and cover selection, ordering and the scheduler’s result construction.

| Operation | HTTP median | HTTP p95 | Direct median | Direct p95 |
| --- | ---: | ---: | ---: | ---: |
| Dataset list | 1.3805 | 2.2528 | — | — |
| Seven model metrics | 4.2943 | 5.1067 | — | — |
| 50 benchmark cycle rows | 4.3031 | 5.0518 | — | — |
| Historical count schedule, 38 candidates | 2.5324 | 2.9326 | 0.0927 | 0.1114 |
| Custom Knapsack schedule, 200 synthetic candidates | 13.6976 | 15.6833 | 9.0681 | 10.4156 |

Cold readiness validated both frozen holdouts in a **1,141.25 ms** HTTP round trip. Measurements describe this host and these read/scheduling requests. No model fit or prediction inference ran through the service. The readiness check covers the frozen ABB data, and optional MLflow reads report their own availability.

## 2026-12-11 · M6 complete

The dark local dashboard provides Overview, Test Scheduler, Benchmark Explorer, Model Registry, Data Lineage and an M7 Monitoring placeholder. It reads actual FastAPI responses. The overview shows 57,854 executions across 672 CI cycles, three MLflow experiments including the empty default, 14 historical runs, four registered versions and five recorded DVC stages. Benchmark comparisons include every frozen strategy and the random baseline. The local scheduler supports replay, custom estimates, selectable algorithms, mandatory IDs, count and custom cost budgets, schedule history, and JSON/CSV export.

| Check | Command and measured result |
| --- | --- |
| Locked dependencies | `UV_CACHE_DIR=.uv-cache UV_OFFLINE=1 uv sync --locked` succeeded. `npm --prefix frontend ci --offline --no-audit --no-fund` with the populated task cache installed 215 packages. The frontend used Node.js 24.22.3 and npm 11.19.1. |
| Python regression | `UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 uv run --locked pytest` passed **125 tests in 36.03 s**. The two warnings come from the existing SQLAlchemy loader and MLflow pyfunc input-example behavior. |
| Browser | `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm --prefix frontend run test:e2e` passed **9 tests in 30.5 s** using Chrome 158.0.8127.107 and Playwright 1.66.0. Both scheduling modes, budget changes, mandatory conflicts, export, history, comparison, registry, lineage, degraded artifacts and responsive navigation were exercised. The tests used two localhost FastAPI processes, including one intentionally configured with missing frozen reports and MLflow data. A browser connection-abort test verified retry. |
| Frontend checks | `npm --prefix frontend run lint`, `npm --prefix frontend run typecheck` and `npm --prefix frontend run build` succeeded. Vite 8.4.2 built in **736 ms**. The main JavaScript chunk is **281.17 kB (90.16 kB gzip)**, CSS is **18.10 kB (5.00 kB gzip)**, and the lazy benchmark chunk is **466.95 kB (131.20 kB gzip)**. |
| Production smoke | Served the built Vite application on port 5173, FastAPI on 8000 and MLflow on 5000, all on `127.0.0.1`. MLflow served a temporary copy of the historical tracking store. FastAPI resolved both Paint Control aliases over HTTP. A Chromium browser generated and rendered a Paint Control cycle 300 count schedule for 10 executions through the built application. |
| Artifact preservation | `sha256sum -c data/m56-verification/frozen-before.sha256` matched all 113 original files. The DVC manifests, pinned ABB source configuration and recorded reproduction recipe also match their tracked versions. |

The API latency measurements are in the M5 entry. The ignored `data/m56-verification/` directory contains the measurement and regression logs, production smoke output, and the starting checksums. Exact setup, service commands, localhost URLs and configuration overrides are in [README.md](README.md).

The ABB benchmark remains retrospective and covers observed executions. Cost-based scheduling requires custom integer estimates with consistent units. DVC reports the changed application source and uv lock as modified pipeline dependencies, so the dashboard describes the recorded M4 reproduction. No ABB models were retrained and no additional industrial datasets were downloaded. This completes the local M6 handoff for a separately authorized M7.

## 2026-12-11 · M7 complete

The replay covers the previously observed ABB holdouts as exploratory retrospective evidence. It assumes observed execution candidates and full feedback from completed earlier cycles. Each cycle's rankings were prepared before its outcomes were queried. The fixed reference uses the last 24 validation cycles. Monitoring uses disjoint eight-cycle batches and the final five-cycle Paint Control batch. Promotion evidence uses up to 160 completed training cycles, followed by 12 calibration cycles and 16 comparison cycles. Policy parameters and the ordered M2 feature contract are in [config/m7.toml](config/m7.toml) and [ARCHITECTURE.md](ARCHITECTURE.md#m7-adaptive-evaluation-protocol-v1).

Evidently **0.7.23** is the new direct runtime dependency. Its import relies on a pandas helper removed in 3.1, so uv constrains the existing transitive pandas dependency to **3.0.6**. No frozen bundles were regenerated in place. MLflow warned that the historical model packages declare pandas 3.1.2. Their loaded predictions matched both original aliases exactly on all 14,842 probabilities across the two datasets. Each replay report contains Evidently's raw Jensen–Shannon distance and the application records base-2 distances, missingness, invalid values, sample counts, distribution bins, outcome prevalence, AP, ROC-AUC, Brier, reliability, execution-budget recall, and APFD-style. [Evidently compatibility issue](https://github.com/evidentlyai/evidently/issues/1974)

### Benchmark results

Recall pools failed executions and uses the same floored per-cycle budgets and execution candidates for all four strategies. AP and Brier pool executions. APFD-style averages across cycles containing failures.

| Dataset | Strategy | Recall 10% | Recall 20% | Recall 30% | Recall 50% | AP | Brier | APFD-style |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Paint Control | Frozen validation-selected | 32.11% | 42.81% | 48.49% | 58.19% | 0.3704 | 0.0639 | 0.6859 |
| Paint Control | Frozen smoothed history | 41.81% | 54.18% | 64.55% | 78.60% | 0.4075 | 0.0796 | 0.8445 |
| Paint Control | Periodic | 32.11% | 42.81% | 48.49% | 58.19% | 0.3704 | 0.0639 | 0.6859 |
| Paint Control | Drift/performance triggered | 35.12% | 45.48% | 49.50% | 60.87% | 0.3835 | 0.0597 | 0.7295 |
| IOF/ROL | Frozen validation-selected | 18.09% | 31.23% | 42.40% | 63.75% | 0.6511 | 0.1923 | 0.6319 |
| IOF/ROL | Frozen smoothed history | 18.84% | 33.21% | 45.14% | 67.33% | 0.6928 | 0.1733 | 0.6339 |
| IOF/ROL | Periodic | 18.09% | 31.23% | 42.40% | 63.75% | 0.6511 | 0.1923 | 0.6319 |
| IOF/ROL | Drift/performance triggered | 18.09% | 31.23% | 42.40% | 63.75% | 0.6511 | 0.1923 | 0.6319 |

The 53 Paint Control cycles contained 3,782 executions and 299 failures. The 48 IOF/ROL cycles contained 3,639 executions and 1,316 failures. Frozen smoothed history gave the highest recall across all four budgets in both datasets. The Paint Control triggered policy improved 20% recall over the frozen selected model by 2.68 percentage points and reduced Brier from 0.0639 to 0.0597. Both adaptive IOF/ROL policies and the periodic Paint Control policy continued to use the original selected model throughout their replay.

### Observed monitoring and policy activity

Each policy monitored its own active forecasts. Feature and prediction alerts summarize marginal differences. Performance and calibration signals compare with the fixed validation anchor. These observations establish no causal change in how the input relates to outcomes.

| Dataset | Policy | Windows | Feature drift | Prediction drift | Prevalence | Performance | Calibration | Trigger cutoffs | Learned fits | Candidate rejections | Promotions | Fit seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Paint Control | Periodic | 7 | 7 | 7 | 1 | 4 | 2 | 331 | 2 | 3 | 0 | 1.492 |
| Paint Control | Triggered | 7 | 7 | 7 | 1 | 3 | 1 | 315, 331, 347 | 6 | 8 | 1 | 5.237 |
| IOF/ROL | Periodic | 6 | 6 | 5 | 3 | 1 | 1 | 296 | 2 | 3 | 0 | 0.452 |
| IOF/ROL | Triggered | 6 | 6 | 5 | 3 | 1 | 1 | 288, 304 | 4 | 6 | 0 | 1.151 |

There were 26 monitored policy windows covering 13 distinct chronological batches. No window raised a missingness increase or invalid-values alert. All five triggered-policy training rounds came from sustained feature drift. The periodic policy made two scheduled attempts. The seven total rounds produced 14 learned fits and seven fixed smoothed-baseline evaluations, with one MLflow run and one verified registered candidate version per strategy and round. Measured fit plus calibration time was 8.332 s. All effective native fit pools were at most four threads with one-thread BLAS. Reference anchors were cycles 276–299 in Paint Control and 249–272 in IOF/ROL.

### Candidate metrics and registry decisions

Metrics below come from the decision-time comparison window for each round. The artifacts include incumbent and baseline metrics, paired bounds, exact window fingerprints, and each rejection reason. LC is the logistic challenger. XGB uses the original dataset-specific tuned configuration. SH is the fixed smoothed history formula.

| Dataset / policy | Cutoff | LC recall / AP / Brier | XGB recall / AP / Brier | SH recall / AP / Brier | Decision |
| --- | ---: | --- | --- | --- | --- |
| Paint Control / triggered | 315 | 95.12% / 0.5207 / 0.0247 | 73.17% / 0.3280 / 0.0252 | 90.24% / 0.5239 / 0.0664 | Promoted logistic v2 from cycle 316 and rejected two candidates |
| Paint Control / periodic | 331 | 46.30% / 0.4341 / 0.2083 | 45.68% / 0.4733 / 0.1439 | 43.83% / 0.4190 / 0.1098 | Rejected all three |
| Paint Control / triggered | 331 | 46.30% / 0.4341 / 0.2083 | 45.68% / 0.4733 / 0.1439 | 43.83% / 0.4190 / 0.1098 | Rejected all three |
| Paint Control / triggered | 347 | 50.62% / 0.5059 / 0.0677 | 53.09% / 0.5470 / 0.0696 | 53.09% / 0.5725 / 0.0683 | Rejected all three |
| IOF/ROL / triggered | 288 | 39.82% / 0.4976 / 0.1653 | 28.60% / 0.4278 / 0.1791 | 41.88% / 0.5795 / 0.1413 | Rejected all three |
| IOF/ROL / periodic | 296 | 28.21% / 0.6451 / 0.2303 | 27.44% / 0.6266 / 0.2441 | 28.46% / 0.7298 / 0.1894 | Rejected all three |
| IOF/ROL / triggered | 304 | 28.54% / 0.7140 / 0.2625 | 26.34% / 0.6576 / 0.2878 | 27.80% / 0.7270 / 0.2081 | Rejected all three |

The Paint Control triggered policy promoted logistic v2 at decision cutoff 315, effective from cycle 316. The decision compared 1,253 executions and 41 failures over cycles 300–315. Recall at 20% was 95.12%, versus 21.95% for the incumbent and 90.24% for smoothed history. The paired lower recall differences were +28.57 percentage points versus the incumbent and 0.00 versus smoothed history. Candidate AP was 0.5207 and Brier was 0.0247. Twenty candidates were rejected for champion recall or paired uncertainty, baseline recall, AP, Brier, or ECE guardrails. All comparison and promotion decisions used the declared windows at their cutoffs.

| Dataset / policy | Versions under `abb-evaluation-v1` | `adaptive-champion` |
| --- | --- | --- |
| Paint Control / periodic | v1–v4 | v1 frozen selected |
| Paint Control / triggered | v1–v10 | v2 logistic |
| IOF/ROL / periodic | v1–v4 | v1 frozen selected |
| IOF/ROL / triggered | v1–v7 | v1 frozen selected |

Each original `parikshakai-{dataset}` model retains `validation-selected` at v1 and `historical-reference` at v2. The earlier incomplete Paint Control attempt `abb-v1` remains auditable. It initialized two isolated champions and registered one challenger before a metrics logging API error ended the attempt. Its candidate evidence was recovered from its verified bundle and cutoff and logged as an aborted replay. The complete comparison uses `abb-evaluation-v1`. The synthetic lifecycle fixture verifies initialization v1, approved promotion v2 and explicit rollback v1, including source, target and reason, without changing the industrial replay aliases.

### Verification and resource measurements

- GNU time measured **37.37 s** wall time, **63.26 s** user CPU, **3.69 s** system CPU and **509,000 KiB** peak RSS for both datasets in the primary replay. The per-dataset elapsed times were 20.66 s for Paint Control and 11.72 s for IOF/ROL, cumulative process RSS high-water marks of 480,396 and 509,000 KiB. The difference from total time includes process startup and import overhead.
- DVC **3.67.1** reran all five stages in an isolated temporary no-SCM workspace in **46.80 s** with **346,020 KiB** peak RSS. The comparison caught and the source fix corrected a CSV column ordering regression from the initial refactor. The final normalized snapshots and feature exports and manifests were byte-identical. All 51,947 score identities and threshold decisions matched, with maximum absolute differences of `4.44e-16` on Paint Control and `3.33e-16` on IOF/ROL, all from random forest. The 17,170 non-timing scheduler rows, the 20 deterministic dataset reports, the two deterministic synthetic cost files and the benchmark protocol matched. The recorded M4 pipeline lock and outputs were preserved.
- The full Python suite passed **147 tests in 69.59 s**. Tests covered controlled drift, stability, missing data and single-class windows, chronological cutoffs, model validation, alias failure before and after an update, interrupted acknowledgements, reconciliation, synthetic rollback, and read-only API behavior. The 32 warnings came from dependency deprecations and MLflow's model input-example recommendation.
- Frontend lint, TypeScript checking, and the production build passed. Vite built in **547 ms**. The browser suite passed **11 tests in 30.9 s** against loopback FastAPI and real replay records, including missing-monitoring handling and model lifecycle navigation.
- All **113** original file SHA-256 checks passed. The frozen registry probability verification had zero maximum absolute error for each of the four alias/dataset pairs.

The dashboard reads eight paginated versioned resources for monitoring summaries, drift, labeled performance, decisions, candidates, lifecycle history, active versions and benchmark comparisons. It shows current and reference distributions, the cutoff and scoring version, alert counts, a trend chart, decisions, rollbacks when recorded, and the frozen comparison. Model Registry exposes both the historical aliases and adaptive identities. All fitting and alias writes are explicit CLI operations.

An independent repeat imported the pinned historical artifacts into a fresh MLflow store and reproduced all benchmark metrics, 26 windows and alerts, 26 retraining decisions, 21 candidate assessments and the same cycle-315 promotion. Fit time and run IDs are specific to each execution. The repeat took **42.74 s** and peaked at **510,208 KiB**. The explicit CLI rollback in the repeat registry restored Paint Control v1 from v2 and reconciled to the same v1. The primary exploratory replay still resolves Paint Control's triggered alias to v2.

### Reproduction commands

Run from the repository root. These commands assume the pinned ABB data, original frozen outputs, and historical MLflow imports are on disk. For a new replay, choose a fresh namespace and output directory.

```bash
export UV_CACHE_DIR=.uv-cache UV_OFFLINE=1
export MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 DO_NOT_TRACK=1
uv sync --locked
mkdir -p data/m7-verification
uv run --locked parikshakai adaptive --namespace abb-dry-run-next \
  replay paintcontrol iofrol --promotion dry-run --output data/m7-dry-run-next
/usr/bin/time -v -o data/m7-verification/replay-next.time \
  uv run --locked parikshakai adaptive --namespace abb-evaluation-next \
  replay paintcontrol iofrol --promotion automatic --output data/m7-evaluation-next
uv run --locked parikshakai tracking verify paintcontrol iofrol
sha256sum -c data/m56-verification/frozen-before.sha256
```

For a repeat with isolated MLflow and application databases, the stored historical M2/M3 source directories are reused. The final two commands below verify the triggered Paint Control replacement and roll it back in the isolated repeat registry.

```bash
repeat_uri="sqlite:///$PWD/data/m7-verification/repeat-next-mlflow/tracking.db"
uv run --locked parikshakai tracking --tracking-uri "$repeat_uri" import paintcontrol iofrol
uv run --locked parikshakai adaptive --namespace abb-repeat-next --tracking-uri "$repeat_uri" \
  --database data/m7-verification/repeat-next-app.db replay paintcontrol iofrol \
  --promotion automatic --output data/m7-repeat-next
uv run --locked parikshakai adaptive --namespace abb-repeat-next --tracking-uri "$repeat_uri" \
  --database data/m7-verification/repeat-next-app.db lifecycle active paintcontrol --strategy triggered
uv run --locked parikshakai adaptive --namespace abb-repeat-next --tracking-uri "$repeat_uri" \
  --database data/m7-verification/repeat-next-app.db lifecycle rollback paintcontrol --strategy triggered \
  --version 1 --approve --reason "Verify rollback in the independent retrospective reproduction registry"
```

For operator review, use `--promotion review` and inspect `candidates` and `retraining` in the dashboard. Use `lifecycle promote DATASET --strategy POLICY --version VERSION --approve --reason REASON` in that namespace to apply the selected eligible challenger to the isolated replay alias. Use `lifecycle reconcile` after an interrupted transition. The lifecycle commands use the local SQLite tracking URI.

```bash
project_root="$PWD"
dvc_workspace="$(mktemp -d /tmp/parikshakai-m7-dvc.XXXXXX)"
mkdir -p "$dvc_workspace/.dvc" "$dvc_workspace/data/raw"
cp -a pyproject.toml uv.lock .python-version .dvcignore .gitignore dvc.yaml dvc.lock config src "$dvc_workspace/"
cp data/raw/*.csv data/raw/*.csv.dvc "$dvc_workspace/data/raw/"
cat > "$dvc_workspace/.dvc/config" <<'DVC'
[core]
    no_scm = true
    site_cache_dir = ../data/dvc-site-cache
    check_update = false
    autostage = false
DVC
(
  cd "$dvc_workspace"
  export UV_CACHE_DIR="$project_root/.uv-cache" DVC_NO_ANALYTICS=1
  uv sync --locked
  /usr/bin/time -v uv run --locked dvc repro --force --no-run-cache
  uv run --locked dvc status
  ln -s "$project_root/data/m2" "$project_root/data/m3" "$project_root/data/normalized" data/
  uv run --locked python "$project_root/data/m4-verification/compare.py"
)
```

```bash
uv run --locked pytest
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
uv run --locked python - <<'PY'
import sqlite3
with sqlite3.connect("data/app/schedules.db") as source, sqlite3.connect(
    "data/m7-verification/playwright-app.db"
) as target:
    source.backup(target)
PY
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm --prefix frontend run test:e2e
```

Verification outputs are under `data/m7-verification/`, including the synthetic and repeat lifecycle journals, frozen alias prediction comparison, DVC comparison and isolated lock, regression logs, replay timings, and the primary replay's SHA-256 manifest. The primary per-dataset outputs are under `data/m7-evaluation/`. The measured use of the local API and the dashboard relies on the application database from the primary replay. The Playwright command uses a copy so browser scheduling tests have their own local state. The CLI creates candidate packages only for trusted local operator workflows and stores them in the configured MLflow artifact root.

### Limitations and M8 readiness

M7 supports local monitoring and manually invoked adaptation. The observed holdouts support retrospective comparison only. The fixed validation anchor can exaggerate alert frequency because historical counts accumulate and its labels overlap the original model selection. Whole-cycle paired bootstrap gives a descriptive lower bound from small samples of four-cycle blocks. A repeated case can still correlate outcomes across blocks. The replay assumes full feedback and observed candidates, and the performance figures report ranking quality and compute overhead. A future CI integration needs timestamped candidate plans, outcomes and pre-execution cost estimates, a new chronological evaluation cohort, and behavior measured under selective feedback. GitHub Actions, Docker and AWS remain deferred.

## 2026-12-11 · M8 local implementation and verification

M8 adds the independent `parikshakai.pytest_ci` CLI and hook reporter, the generated offline dashboard, two GitHub Actions workflows, and Compose packaging for FastAPI, the built React frontend, and optional MLflow. The integrations used Python 3.12.16 and uv 0.13.14 on Ubuntu, with Node.js 24.22.3 and npm 11.19.1 for frontend checks. Industrial replays, training and the Google dataset were outside the M8 workload.

### Prospective execution evidence

Each run wrote a Git-backed candidate manifest, cutoff, labeled duration estimates, JSON/CSV plan and schedule fingerprint before executing tests. The outcome record preserves order, actual phase timing, statuses, and full required candidate coverage. Reprocessing the saved events reproduced all six execution records and their fingerprints. The independent tests also verified that outcomes recorded after a cutoff leave that plan's bytes and estimates intact.

| Workload and mode | Eligible | Selected | Deferred | Completed | Outcomes | Exit | Suite wall (s) |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| ParikshakAI cold, prioritized full, count 20 | 157 | 20 | 137 | 157 | 157 passed | 0 | 85.489 |
| ParikshakAI informed, fast feedback, 10 estimated seconds | 157 | 134 | 23 | 157 | 157 passed | 0 | 100.559 |
| ContextForge cold, prioritized full, count 20 | 129 | 20 | 109 | 129 | 120 passed, 9 skipped | 0 | 6.762 |
| ContextForge informed, fast feedback, 1 estimated second | 129 | 92 | 37 | 129 | 120 passed, 9 skipped | 0 | 12.987 |
| Generated fixture cold, prioritized full, count 2 | 5 | 2 | 3 | 5 | 3 passed, 1 skipped, 1 deliberately failed | 1 | 1.076 |
| Generated fixture informed, fast feedback, count 2 | 5 | 2 | 3 | 5 | 3 passed, 1 skipped, 1 deliberately failed | 1 | 1.852 |

| Workload and plan | Discovery (s) | Planning (ms) | Whole-cohort estimate (s) | Actual test phases (s) | Outside finished protocols (s) | Reporter writes (ms) | First failure (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ParikshakAI cold | 3.875 | 22.595 | 157.000 | 75.246 | 10.121 | 34.062 | — |
| ParikshakAI informed | 4.429 | 37.244 | 75.246 | 86.412 | 14.040 | 19.245 | — |
| ContextForge cold | 3.075 | 2.009 | 129.000 | 3.451 | 3.225 | 12.559 | — |
| ContextForge informed | 3.625 | 7.714 | 12.449 | 4.928 | 7.872 | 59.122 | — |
| Generated fixture cold | 0.918 | 0.954 | 5.000 | 0.229 | 0.798 | 0.939 | 0.849 |
| Generated fixture informed | 0.717 | 1.069 | 1.229 | 0.254 | 1.534 | 0.888 | 0.680 |

The duration comparison uses the same completed node IDs on both sides and sums pytest's setup, call and teardown measurements for actual time. The cold estimate assigns one second to each node. The history estimate retains that default for skipped IDs without eligible timing. Discovery is an extra collect-only process. Planning time covers history reading, estimation, selection and fingerprint construction. Suite wall time includes re-collection, both pytest processes when applicable, and orchestration. Time outside finished protocols sums process time less completed test-protocol intervals. Reporter-write time is measured inside the hooks and overlaps the other measurements. These are individual runs with host and fixture variation.

The generated fixture is independent and uses seed 42. Its source SHA-256 is `2cefb615b15cf63315f4a8a4365b5424ff19c356f8a3500e673573aa46cfcf67`. Its deliberate failure moved from fifth in the cold run to first in the informed run. The informed selected phase exited 1 and the deferred phase ran all three remaining candidates and exited 0. The comprehensive result stayed at exit 1. The isolated MLflow store contains two measured runs and two versions of the JSON baseline estimates. The optional local MLflow HTTP service resolved `fixture-active` to version 2.

ParikshakAI's measured base commit was `f34cbd893f097f4c01f921d5e4cd1d54329bfe2e`. Its manifests also fingerprinted the working-tree M7 and M8 changes. ContextForge ran at `13588f9d82bfaee3b97a64ca82cadc07eb9a2606` from a temporary checkout. Its lock and `pyproject.toml` require Python 3.12 and include FastAPI, LangChain/LangGraph, sentence-transformers, CPU Torch, Qdrant and pytest. The run reused its existing Python 3.12.16 environment and read the existing pinned MiniLM model through a link in the copy. Live service tests retained their normal skips. The original ContextForge Git status was clean before and after. A restricted-sandbox attempt stalled in the first API test and produced exit 124, an interrupted test and zero completed candidates. Loopback permission enabled the successful repeat. The two real workloads yielded no natural failures and provide no effectiveness estimate.

### Regression, CI and packaging checks

- `uv sync --locked` and `uv run --locked pytest` succeeded. The direct run passed **157 tests in 74.10 s** with 32 warnings from existing framework deprecations and the MLflow input-example recommendation. The ten M8 cases cover immutable cutoffs, node changes, retries and duplicate handling, strict budgets, fallback, phase timing, interrupts and fixture reproducibility. The separate integration smoke passed.
- `npm ci`, lint, TypeScript checks and both production builds passed. The loopback API build took **670 ms** and the container-style same-origin build took **663 ms**. Chrome 158 ran **13 passing Playwright tests** across 11 original dashboard cases and 2 offline production-preview cases. The original tests used an isolated SQLite copy of the M7 records.
- `bash scripts/setup.sh` and `bash scripts/start.sh --demo` succeeded. Loopback HTTP verified the dashboard, API readiness, fixture evidence and optional MLflow health and alias resolution. The fixture path uses its own SQLite and artifact directories. A locked non-editable package installation in a separate workspace with no industrial files served the fixture successfully and returned an empty industrial dataset list.
- All **113 original SHA-256 checks** passed. Both datasets retain `validation-selected` v1 and `historical-reference` v2. The largest absolute prediction discrepancy was **0.0** for all four alias/dataset pairs. The primary M7 adaptive aliases resolve to the recorded versions v1/v2 for Paint Control and v1/v1 for IOF/ROL, in periodic/triggered order.
- actionlint 1.7.12 accepted both pinned workflows. Local equivalents passed with installed Chrome. Hosted workflow execution remains pending because this checkout has no Git remote.
- The Compose file passed the upstream JSON Schema check. Docker Hub and GHCR published the pinned base image references. Docker, Compose and the daemon socket were absent. Container build, Compose startup and HTTP smoke inside containers remain blocked. Docker installation prerequisites and commands are in README.md.
- M8 is locally verified. Hosted and container runs remain outstanding. Prospective prioritization claims require fresh chronological runs with observed natural failures and a fair baseline. M9 awaits explicit direction.

### Reproduction commands

Run from the repository root with a fresh evidence parent. Loopback-enabled local execution is required for existing API integration tests.

```bash
export UV_CACHE_DIR="$PWD/.uv-cache" MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 DO_NOT_TRACK=1
uv sync --locked
history="data/m8-repeat"
uv run --locked python -m parikshakai.pytest_ci --repo . --repository ParikshakAI --timeout 240 \
  run --output "$history/cold" --history "$history" --count 20 \
  --mandatory tests/test_abb_csv.py::test_three_cycles_get_three_partitions --mode prioritized-full
uv run --locked python -m parikshakai.pytest_ci --repo . --repository ParikshakAI --timeout 240 \
  run --output "$history/informed" --history "$history" --seconds 10 --mode fast-feedback
uv run --locked pytest
uv run --locked parikshakai tracking verify paintcontrol iofrol
sha256sum -c data/m56-verification/frozen-before.sha256
bash scripts/setup.sh
bash scripts/start.sh --demo
```

In another terminal, use an isolated ContextForge checkout and the existing compatible interpreter and MiniLM files. Use a fresh history parent for a cold measurement.

```bash
context_source="$(realpath ../ContextForge)"
context_copy="$(mktemp -d /tmp/parikshak-contextforge.XXXXXX)"
git clone --no-local "$context_source" "$context_copy/checkout"
mkdir -p "$context_copy/checkout/.local"
ln -s "$context_source/.local/models" "$context_copy/checkout/.local/models"
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
export LANGSMITH_TRACING=false TOKENIZERS_PARALLELISM=false
history="data/m8-contextforge-repeat"
.venv/bin/python -m parikshakai.pytest_ci --repo "$context_copy/checkout" \
  --repository anmolgupta262186-ctrl/ContextForge --python "$context_source/.venv/bin/python" --timeout 90 \
  run --output "$history/cold" --history "$history" --count 20 --mode prioritized-full
.venv/bin/python -m parikshakai.pytest_ci --repo "$context_copy/checkout" \
  --repository anmolgupta262186-ctrl/ContextForge --python "$context_source/.venv/bin/python" --timeout 90 \
  run --output "$history/informed" --history "$history" --seconds 1 --mode fast-feedback
```

The local logs, phase events, manifests, plans, execution fingerprints, demo evidence, hashes, and registry checks are under `data/m8-verification/`. Primary folders are `parikshakai-cold`, `parikshakai-informed`, `contextforge-final`, and `demo-final`. The [operations guide](docs/OPERATIONS.md) contains the reusable CI caller, browser, Docker and pinned industrial reproduction commands.

## 2026-12-11 · M9A final technical audit

The [final audit](docs/FINAL_AUDIT.md) contains the SPEC traceability matrix, findings, release decision, exact verification commands and measured limitations. The audited M8 base is `d28507b16a6074df47c3d818de7c1b4354cab338`. M9A corrected CI exit propagation and started-node counts, required a completed round winner before adaptive promotion, preserved the decision cutoff on manual promotion, and added the frozen-output comparison utility to the release source.

- Locked Python regression passed **159 tests** in **50.61 s** in the working tree and **53.51 s** in the isolated ABB-free checkout. The standalone CI smoke passed in **3.09 s**. Frontend lint and typecheck passed. The clean production build took **639 ms**. Final Playwright runs passed **13 tests**, with 11 industrial cases in **23.4 s** and two offline production cases in **4.8 s**.
- Fresh pinned fetch and the five-stage fixed DVC recipe reproduced 51,947 holdout forecasts within 1e-12 and all 17,170 non-timing scheduler rows. The final source repeat took **30.71 s**. A cache-restored feature file matched byte-for-byte. The selected tuned XGBoost remained frozen. Smoothed history ranked better on both observed industrial holdouts.
- The independent adaptive repeat reproduced all four policies' result maps on both datasets, including the cutoff-315 Paint Control replacement. Explicit rollback restored v1 in the audit-only registry. All **113 original** and **32 adaptive replay** hashes matched. The four original alias predictions had maximum absolute difference **0.0**.
- Both real pytest workloads paid for a second full collection in fast-feedback mode. Setup and call time also rose. The preserved controlled failure moved fifth to first. Neither real suite supplied natural failures or a controlled CI speedup estimate.
- npm audit returned zero findings. pip-audit returned five unique advisories across two DVC dependencies. Current PyPI releases supplied no fixed upgrade. The source-only publication verdict is conditional on disclosure and trusted local use. General deployment remains on hold. Actionlint and the Compose schema check passed. Docker runtime is blocked and hosted GitHub Actions is pending.
- Verification evidence stays in ignored `data/m9a/`. ContextForge and original registry aliases were preserved. The audit ends at M9A.

## 2026-12-11 · M9B portfolio documentation and publication preparation

The [README](README.md) presents the architecture, benchmark evidence and its limits, with detailed commands in the [operations guide](docs/OPERATIONS.md). The [publication packet](docs/PUBLICATION.md) includes proposed v1.0.0 notes, repository metadata, resume bullets, and the final checklist. Added the standard Apache 2.0 text for original source and documented the separate ABB attribution and redistribution uncertainty. The [security policy](SECURITY.md) discloses the five known DVC dependency advisories and the trusted-local-use boundaries.

### Verification

- `npm_config_cache=/tmp/parikshak-npm-cache npm_config_offline=true bash scripts/setup.sh` passed locked uv and npm installation from populated caches. `bash scripts/start.sh --demo` launched with offline uv and a fresh ignored output, served the frontend and ready API on loopback, and returned an empty industrial dataset list. Both seed-42 runs recorded five completed candidates, expected pytest exit 1, and local MLflow baseline versions. No paid services were used.
- `uv run --locked pytest` passed **159 tests in 51.77 s** with 34 warnings. Frontend lint, typecheck, and the production build passed. Vite reported **580 ms** for the build. The two existing Playwright suites passed **11 industrial tests in 21.3 s** and **2 offline tests in 4.7 s** using installed Chrome. Industrial browser verification used a SQLite copy. An initial industrial browser launch collided with a running Vite instance and passed on the subsequent serialized run.
- Playwright captured eight 1600 × 1250 PNGs using the real local application. Seven show generated fixture evidence. The historical scheduler shows expected missing-artifact behavior in a separate ABB-free workspace. The generated count schedule selected two and deferred three candidates. The cost capture used bounded Knapsack with a 1,200-unit budget. The fixture Monitoring view shows baseline activation events. The industrial adaptive lifecycle is described using the audited results.
- Verified both ABB input byte counts and SHA-256 pins. Ran `uv run --locked python scripts/compare-frozen.py data data/m9a/industrial-final/data/m4-reproduction` against saved M9A outputs. It matched 51,947 holdout scores within 1e-12 and 17,170 non-timing scheduling rows. No training ran. All 113 original and 32 adaptive artifact hashes matched. `uv run --locked parikshakai tracking verify paintcontrol iofrol` returned 0.0 maximum absolute error for all four alias/dataset pairs and emitted the existing pandas version mismatch warning.
- Checked relative Markdown targets and anchors, eight screenshot references and dimensions, and rendered all four Mermaid diagrams in Chrome using a temporary Mermaid 11.12.2 install outside the project. Compared the license to the installed standard Apache 2.0 text. `git diff --check`, actionlint, and Compose JSON Schema validation passed. Hosted CI and Docker runtime verification remain pending.
- Audited the 111 tracked paths, empty staging area, and 14 new publication files for 125 proposed paths. Reviewed six reachable commits, 111 historical paths, and 168 historical blobs. File inventory, artifact signatures, and credential patterns found no unintended data, serialized industrial models, application or tracking databases, caches, environments, credentials, or generated temporary files. This was a scoped scan. The two raw DVC pointers are intentional. Replaced run-specific temporary paths in the public audit commands with portable equivalents.
- Verification logs and the exact proposed and historical inventories are in ignored `data/m9b/`. No publication blocker was found within the source-only scope. Public deployment remains deferred and publication awaits explicit direction.

## 2026-12-11 · Frontend redesign

The six dashboard views and their offline demo counterparts now share a warm-white workspace, a collapsible outline-icon sidebar, compact metric groups, neutral tables and controls, and a muted chart palette. The scheduler groups candidate input, budget, and selection and ordering controls, explains each scheduling mode inline, labels the active budget unit, and presents selected and deferred results alongside JSON and CSV exports. Desktop and mobile navigation retain the six existing routes. The redesign uses the existing API and frozen industrial results.

### Verification

- `UV_CACHE_DIR=.uv-cache uv sync --locked` checked 192 installed packages. `UV_CACHE_DIR=.uv-cache UV_OFFLINE=1 MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 uv run --locked pytest` passed **159 tests in 55.44 s** with 34 warnings. The initial sandboxed run could not open loopback sockets and timed out in ten API tests. The full suite passed when rerun with loopback access.
- `npm --prefix frontend run lint`, `npm --prefix frontend run typecheck`, and the Vite production build passed. The build used for offline Playwright verification took **426 ms**.
- `npm --prefix frontend run test:e2e` passed **11 industrial tests in 23.2 s** using installed Chrome, loopback FastAPI and a SQLite copy containing the monitoring replay. With `PLAYWRIGHT_DEMO_DIR` pointing at newly generated evidence and `VITE_API_URL` set at build time to the test API, the same command passed **2 offline production tests in 5.9 s**. Existing selectors and tests were retained.
- A separate Chrome audit rendered all six industrial pages at **1440, 390, and 320 px** with **zero document-level horizontal overflow**. At each width, the browser successfully fetched **27 distinct FastAPI paths**, ran a cost-budget schedule, switched between selected and deferred executions, and opened a Monitoring distribution table. Wide tables and charts scrolled inside their containers. The audit checked desktop sidebar collapse and expansion, and mobile menu navigation and Escape focus restoration.
- Measured color contrast was **14.56:1** for primary text on the workspace, **5.77:1** for secondary text on the workspace, **5.28:1** for secondary text on the sidebar, and **4.61:1** for placeholders on white. Status text measured **5.68:1–6.01:1** across its semantic fills. The focus outline measured **4.86:1** on the sidebar, and the three monitoring series measured at least **4.87:1** against white.
- Recaptured all eight README screenshots at 1600 × 1250. Seven use the generated seed-42 pytest fixture and its measured local responses. The historical scheduler capture shows an artifact-unavailable state from an ABB-free workspace. The fixture API returned an empty industrial dataset list. Existing screenshot paths were reused.

Verification logs and the generated evidence are in ignored `data/frontend-refresh/`. The [operations guide](docs/OPERATIONS.md#start-locally) documents the local FastAPI and Vite commands.
