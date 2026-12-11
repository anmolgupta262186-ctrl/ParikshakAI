"""Synthetic optimizer checks and local scheduler timing."""

from dataclasses import asdict
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from random import Random
from time import perf_counter_ns

from .features import write_csv, write_json
from .replay import latency_summary
from .scheduling import Candidate, CostBudget, CountBudget, order, select


def benchmark_synthetic(directory: Path) -> None:
    directory.mkdir()
    fixture = [
        Candidate(1, "a", 0.80, 3), Candidate(2, "b", 0.50, 2),
        Candidate(3, "c", 0.50, 2), Candidate(4, "required", 0.20, 1),
    ]
    budget = CostBudget(5)
    optimal = max(
        sum(Fraction(item.probability) for item in subset)
        for count in range(1, len(fixture) + 1)
        for subset in combinations(fixture, count)
        if fixture[-1] in subset and sum(item.estimated_cost for item in subset) <= budget.limit
    )
    outcomes = {}
    for name, params in (
        ("knapsack", {}), ("greedy", {"method": "greedy"}), ("forced_fallback", {"exact_state_limit": 1}),
    ):
        result = select(fixture, budget, mandatory_ids=(4,), **params)
        value = sum(Fraction(item.probability) for item in result.selected)
        if result.budget_used > budget.limit or fixture[-1] not in result.selected:
            raise ValueError(f"synthetic cost feasibility check failed for {name}")
        if name == "knapsack" and value != optimal:
            raise ValueError("synthetic knapsack differs from brute force")
        outcomes[name] = {
            "method_used": result.method, "fallback_reason": result.fallback_reason,
            "cost_used": result.budget_used, "expected_failures": float(value),
            "selected_ids": [item.execution_id for item in result.selected],
            "unselected_ids": [item.execution_id for item in result.unselected],
        }
    write_csv(directory / "cost_candidates.csv", [asdict(item) for item in fixture])
    write_json(directory / "cost_validation.json", {
        "scope": "synthetic cost validation", "cost_units": "synthetic integer units",
        "cost_budget": budget.limit, "mandatory_ids": [4],
        "brute_force_max_expected_failures": float(optimal), "results": outcomes,
    })

    rows = []
    for size in (100, 1_000, 5_000, 10_000):
        rng = Random(42)
        candidates = tuple(Candidate(key, str(key), rng.random(), rng.randint(1, 20)) for key in range(size))
        count_budget = CountBudget(size // 5)
        cost_budget = CostBudget(5 * size)
        operations = {
            "probability_order": lambda: order(candidates),
            "random_order": lambda: order(candidates, method="random", seed=42),
            "heap_order": lambda: order(candidates, method="heap"),
            "shortest_order": lambda: order(candidates, method="shortest"),
            "ratio_order": lambda: order(candidates, method="ratio"),
            "count_selection": lambda: select(candidates, count_budget),
            "greedy_cost_selection": lambda: select(candidates, cost_budget, method="greedy"),
            "knapsack_cost_selection": lambda: select(candidates, cost_budget),
        }
        for name, operation in operations.items():
            warm = operation()
            if name.endswith("cost_selection") and warm.budget_used > cost_budget.limit:
                raise ValueError(f"synthetic scalability budget exceeded for {name}")
            elapsed = []
            for _ in range(21):
                start = perf_counter_ns()
                result = operation()
                elapsed.append(perf_counter_ns() - start)
                del result
            rows.append({
                "scope": "synthetic scalability", "candidate_count": size, "operation": name,
                "budget": (cost_budget.limit if name.endswith("cost_selection") else
                           count_budget.limit if name == "count_selection" else None),
                "method_used": warm.method if name.endswith("selection") else None,
                "fallback_reason": warm.fallback_reason if name.endswith("selection") else None,
                **latency_summary(elapsed),
            })
    write_csv(directory / "scheduler_performance.csv", rows)
