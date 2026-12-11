"""Retrospective ABB observed-execution replay with evaluation-only verdicts."""

from bisect import bisect_right
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import mean, median, stdev
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .features import write_csv, write_json
from .m3_inputs import STRATEGIES, Cycle, Holdout, load_holdout
from .scheduling import Candidate, order
from .sources import Config

BUDGETS = (10, 20, 30, 50, 100)
SEEDS = tuple(range(10))
PROTOCOL = {
    "benchmark": "retrospective observed-execution replay",
    "candidate_scope": "Executed records in each frozen holdout cycle; complete eligible manifests are unavailable.",
    "feedback": "Frozen predictions assume full outcome feedback from completed earlier observed cycles.",
    "budgets_percent": BUDGETS,
    "rounding": "Floor observed candidate count times percentage divided by 100; 100% selects every candidate.",
    "random_seeds": SEEDS,
    "ordering": "Descending probability then ascending numeric execution ID; random shuffles ascending IDs per cycle.",
    "event": "One failing execution is one evaluation event; distinct software defects are unknown.",
    "zero_failure_cycles": "Recall, APFD-style and first-failure rank are undefined. Counts and precision still apply.",
    "zero_selection": "Precision is undefined when no tests are selected. Utilization is undefined for a zero budget.",
    "first_failure_rank": "One-based rank in the full ranking, averaged over cycles containing at least one failure.",
    "apfd_style": "1 - sum(failing execution ranks)/(executions * failures) + 1/(2 * executions), macro over failing cycles.",
    "pooled": "Sum numerators and denominators within the dataset. Rank and APFD-style use cycle macro averages.",
    "random_summary": "Mean across seed summaries; sample standard deviation and min/max are reported separately.",
    "latency": "Wall-clock ranking and prefix computation on prepared candidates; excludes loading and metric evaluation.",
    "case_sensitivity": (
        "One candidate per cycle and recurring test-case ID. The smallest execution ID represents each case and "
        "supplies its probability. The evaluation event is whether any of that case's observed executions failed."
    ),
}


def _divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _mean(values) -> float | None:
    values = [value for value in values if value is not None]
    return mean(values) if values else None


def evaluate_order(
    ranking: tuple[Candidate, ...], verdicts: dict[int, int], selections: dict[int, int],
) -> tuple[dict, list[dict]]:
    """Score a complete ranking and the precomputed count-budget prefixes."""
    keys = [candidate.execution_id for candidate in ranking]
    if len(set(keys)) != len(keys) or set(keys) != verdicts.keys():
        raise ValueError("ranking must cover each evaluated execution exactly once")
    if any(type(value) is not int or value not in (0, 1) for value in verdicts.values()):
        raise ValueError("evaluation verdicts must be binary integers")
    size = len(keys)
    fail_ranks = [rank for rank, key in enumerate(keys, start=1) if verdicts[key]]
    failures = len(fail_ranks)
    first = fail_ranks[0] if failures else None
    apfd = 1 - sum(fail_ranks) / (size * failures) + 0.5 / size if failures else None
    ranking_metrics = {"candidates": size, "failures": failures, "first_failure_rank": first, "apfd_style": apfd}
    budget_metrics = []
    for percent, selected in selections.items():
        budget = count_budget(size, percent)
        if type(selected) is not int or not 0 <= selected <= budget:
            raise ValueError("selection exceeds replay budget")
        detected = bisect_right(fail_ranks, selected)
        budget_metrics.append({
            "budget_percent": percent, "budget_count": budget, "selected": selected, "detected": detected,
            "recall": _divide(detected, failures), "precision": _divide(detected, selected),
            "budget_utilization": _divide(selected, budget),
            "first_failure_rank_within_budget": first if detected else None,
        })
    return ranking_metrics, budget_metrics


def count_budget(candidate_count: int, percent: int) -> int:
    if type(candidate_count) is not int or type(percent) is not int or candidate_count < 0 or not 0 <= percent <= 100:
        raise ValueError("a replay budget requires a nonnegative count and a percentage in [0, 100]")
    return candidate_count * percent // 100


def _replay_cycle(cycle: Cycle, unit: str) -> list[dict]:
    results = []
    runs = [(strategy, None) for strategy in STRATEGIES] + [("random", seed) for seed in SEEDS]
    for strategy, seed in runs:
        candidates = cycle.candidates["constant" if strategy == "random" else strategy]
        start = perf_counter_ns()
        ranking = order(candidates, method="random" if seed is not None else "probability", seed=seed or 0)
        ranking_ns = perf_counter_ns() - start
        selections = {}
        prefix_times = {}
        for percent in BUDGETS:
            start = perf_counter_ns()
            prefix = ranking[:count_budget(len(ranking), percent)]
            prefix_times[percent] = perf_counter_ns() - start
            selections[percent] = len(prefix)
        ranking_metrics, budget_metrics = evaluate_order(ranking, cycle.verdicts, selections)
        for metrics in budget_metrics:
            prefix_ns = prefix_times[metrics["budget_percent"]]
            results.append({
                "unit": unit, "cycle_id": cycle.cycle_id, "strategy": strategy, "seed": seed,
                **ranking_metrics, **metrics, "ranking_ns": ranking_ns, "prefix_ns": prefix_ns,
                "scheduler_ns": ranking_ns + prefix_ns,
            })
    return results


def _case_cycle(cycle: Cycle) -> tuple[Cycle, list[dict]]:
    groups = defaultdict(list)
    for candidate in cycle.candidates["constant"]:
        groups[candidate.test_case_id].append(candidate.execution_id)
    representatives = {case: min(ids) for case, ids in groups.items()}
    by_strategy = {
        strategy: {candidate.execution_id: candidate for candidate in candidates}
        for strategy, candidates in cycle.candidates.items()
    }
    representative_ids = sorted(representatives.values())
    case_candidates = {
        strategy: tuple(candidates[key] for key in representative_ids)
        for strategy, candidates in by_strategy.items()
    }
    case_verdicts = {}
    repeats = []
    for case, ids in groups.items():
        failures = sum(cycle.verdicts[key] for key in ids)
        representative = representatives[case]
        case_verdicts[representative] = int(failures > 0)
        if len(ids) > 1:
            differing = [
                strategy for strategy, candidates in by_strategy.items()
                if len({candidates[key].probability for key in ids}) > 1
            ]
            repeats.append({
                "cycle_id": cycle.cycle_id, "test_case_id": case, "representative_execution_id": representative,
                "execution_count": len(ids), "failing_executions": failures,
                "mixed_verdicts": 0 < failures < len(ids), "differing_score_strategies": ",".join(differing),
            })
    return Cycle(cycle.cycle_id, case_candidates, case_verdicts), repeats


def _budget_summary(rows: list[dict]) -> dict:
    selected = sum(row["selected"] for row in rows)
    detected = sum(row["detected"] for row in rows)
    total_budget = sum(row["budget_count"] for row in rows)
    failures = sum(row["failures"] for row in rows)
    return {
        "cycles": len(rows), "failure_cycles": sum(row["failures"] > 0 for row in rows),
        "selected_cycles": sum(row["selected"] > 0 for row in rows),
        "nonzero_budget_cycles": sum(row["budget_count"] > 0 for row in rows),
        "cycles_detecting_failure": sum(row["detected"] > 0 for row in rows),
        "budget_count": total_budget, "selected": selected, "detected": detected, "failures": failures,
        "macro_recall": _mean(row["recall"] for row in rows), "pooled_recall": _divide(detected, failures),
        "macro_precision": _mean(row["precision"] for row in rows), "pooled_precision": _divide(detected, selected),
        "macro_budget_utilization": _mean(row["budget_utilization"] for row in rows),
        "pooled_budget_utilization": _divide(selected, total_budget),
    }


def _ranking_summary(rows: list[dict]) -> dict:
    return {
        "macro_apfd_style": _mean(row["apfd_style"] for row in rows),
        "mean_first_failure_rank": _mean(row["first_failure_rank"] for row in rows),
        "failure_cycles": sum(row["failures"] > 0 for row in rows),
    }


def latency_summary(samples: list[int]) -> dict:
    return {
        "samples": len(samples), "median_ms": median(samples) / 1_000_000,
        "p95_ms": sorted(samples)[ceil(0.95 * len(samples)) - 1] / 1_000_000,
    }


def _seed_average(rows: list[dict], keys) -> dict:
    return {key: _mean(row[key] for row in rows) for key in keys}


def _variability(rows: list[dict], metrics: tuple[str, ...], **fields) -> list[dict]:
    output = []
    for metric in metrics:
        values = [row[metric] for row in rows if row[metric] is not None]
        output.append({
            **fields, "metric": metric, "seeds": len(values), "mean": _mean(values),
            "sample_sd": stdev(values) if len(values) > 1 else None,
            "min": min(values) if values else None, "max": max(values) if values else None,
        })
    return output


def _summarize(rows: list[dict]) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict]]:
    groups = defaultdict(list)
    for row in rows:
        groups[row["strategy"], row["budget_percent"]].append(row)
    budgets, rankings, seed_rows, variability, latencies = [], [], [], [], []
    for (strategy, percent), group in groups.items():
        if strategy == "random":
            by_seed = defaultdict(list)
            for row in group:
                by_seed[row["seed"]].append(row)
            summaries = [
                {"seed": seed, **_budget_summary(seed_group), **_ranking_summary(seed_group)}
                for seed, seed_group in by_seed.items()
            ]
            seed_rows.extend({"budget_percent": percent, **row} for row in summaries)
            budget = _seed_average(summaries, _budget_summary(by_seed[SEEDS[0]]))
            rank = _seed_average(summaries, _ranking_summary(by_seed[SEEDS[0]]))
            variability.extend(_variability(summaries, (
                "macro_recall", "pooled_recall", "macro_precision", "pooled_precision", "detected",
            ), budget_percent=percent))
            if percent == 100:
                variability.extend(_variability(summaries, (
                    "macro_apfd_style", "mean_first_failure_rank",
                ), budget_percent=None))
        else:
            budget = _budget_summary(group)
            rank = _ranking_summary(group)
        budgets.append({"strategy": strategy, "budget_percent": percent, **budget})
        if percent == 100:
            rankings.append({"strategy": strategy, **rank})
        latencies.append({
            "strategy": strategy, "budget_percent": percent,
            **latency_summary([row["scheduler_ns"] for row in group]),
        })
    return budgets, rankings, seed_rows, variability, latencies


def _comparisons(budgets: list[dict], frozen: str) -> list[dict]:
    by_key = {(row["strategy"], row["budget_percent"]): row for row in budgets}
    results = []
    for percent in BUDGETS:
        for baseline in ("historical", "smoothed", "random"):
            for metric in ("macro_recall", "pooled_recall"):
                value = by_key[frozen, percent][metric]
                reference = by_key[baseline, percent][metric]
                difference = value - reference if value is not None and reference is not None else None
                results.append({
                    "budget_percent": percent, "frozen_strategy": frozen, "baseline": baseline, "metric": metric,
                    "percentage_point_difference": 100 * difference if difference is not None else None,
                    "relative_percent_change": 100 * difference / reference if difference is not None and reference else None,
                })
    return results


def benchmark_dataset(holdout: Holdout, directory: Path) -> None:
    directory.mkdir()
    execution_rows, case_rows, repeat_rows = [], [], []
    for cycle in holdout.cycles:
        execution_rows.extend(_replay_cycle(cycle, "execution"))
        case_cycle, repeats = _case_cycle(cycle)
        repeat_rows.extend(repeats)
        case_rows.extend(_replay_cycle(case_cycle, "case_in_cycle"))
    budgets, rankings, seed_rows, variability, latencies = _summarize(execution_rows)
    case_budgets, case_ranks, case_seeds, case_variability, _ = _summarize(case_rows)
    repeat_counts = {
        "cycles_with_repeats": len({row["cycle_id"] for row in repeat_rows}),
        "repeated_case_cycle_groups": len(repeat_rows),
        "distinct_cases_repeated_within_a_cycle": len({row["test_case_id"] for row in repeat_rows}),
        "executions_in_repeated_groups": sum(row["execution_count"] for row in repeat_rows),
        "additional_executions_beyond_one_per_case_cycle": sum(row["execution_count"] - 1 for row in repeat_rows),
        "max_executions_per_case_cycle": max((row["execution_count"] for row in repeat_rows), default=1),
        "mixed_verdict_groups": sum(row["mixed_verdicts"] for row in repeat_rows),
        "groups_with_differing_scores": sum(bool(row["differing_score_strategies"]) for row in repeat_rows),
        "holdout_case_cycle_candidates": sum(row["candidates"] for row in case_rows
                                            if row["strategy"] == "constant" and row["budget_percent"] == 100),
        "failing_case_cycle_events": sum(row["failures"] for row in case_rows
                                         if row["strategy"] == "constant" and row["budget_percent"] == 100),
        "distinct_holdout_test_cases": len({
            candidate.test_case_id for cycle in holdout.cycles for candidate in cycle.candidates["constant"]
        }),
    }
    comparisons = _comparisons(budgets, holdout.fingerprints["frozen_selected_strategy"])
    write_json(directory / "dataset_summary.json", {
        "dataset": holdout.dataset, "protocol": PROTOCOL, "cohort": holdout.fingerprints["holdout"],
        "budget_metrics": budgets, "ranking_metrics": rankings, "comparisons": comparisons,
        "repeat_counts": repeat_counts, "case_sensitivity_budget_metrics": case_budgets,
        "case_sensitivity_ranking_metrics": case_ranks,
    })
    write_csv(directory / "per_cycle.csv", execution_rows + case_rows)
    write_csv(directory / "budget_recall_curves.csv", budgets)
    write_csv(directory / "apfd_style.csv", [
        {key: row[key] for key in ("strategy", "failure_cycles", "macro_apfd_style")} for row in rankings
    ])
    write_csv(directory / "first_failure_rank.csv", [
        {key: row[key] for key in ("strategy", "failure_cycles", "mean_first_failure_rank")} for row in rankings
    ])
    write_csv(directory / "random_seed_results.csv", [
        {"unit": unit, **row} for unit, rows in (("execution", seed_rows), ("case_in_cycle", case_seeds)) for row in rows
    ])
    write_csv(directory / "random_variability.csv", [
        {"unit": unit, **row} for unit, rows in (("execution", variability), ("case_in_cycle", case_variability)) for row in rows
    ])
    write_csv(directory / "scheduler_latency.csv", latencies)
    write_csv(directory / "repeated_case_groups.csv", repeat_rows, fields=(
        "cycle_id", "test_case_id", "representative_execution_id", "execution_count", "failing_executions",
        "mixed_verdicts", "differing_score_strategies",
    ))
    write_csv(directory / "test_case_sensitivity.csv", case_budgets)
    write_csv(directory / "historical_comparisons.csv", comparisons)
    write_json(directory / "runtime_feasibility.json", holdout.runtime)
    write_json(directory / "fingerprints.json", holdout.fingerprints)


def benchmark(config: Config, datasets: list[str], m2: Path, output: Path, *,
              trained: Path | None = None, features: Path | None = None) -> None:
    from .synthetic_scheduling import benchmark_synthetic

    if output.exists():
        raise ValueError(f"benchmark output already exists; choose a new directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".m3-", dir=output.parent) as staging:
        result = Path(staging) / "run"
        result.mkdir()
        for dataset in datasets:
            holdout = load_holdout(config, dataset, m2, trained=trained, features=features)
            benchmark_dataset(holdout, result / dataset)
        benchmark_synthetic(result / "synthetic")
        write_json(result / "protocol.json", {"datasets": datasets, **PROTOCOL})
        result.rename(output)
