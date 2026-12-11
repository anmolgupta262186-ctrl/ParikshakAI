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
