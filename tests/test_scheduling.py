import json
from dataclasses import asdict
from fractions import Fraction
from itertools import combinations
from random import Random

import pytest

from parikshakai.cli import main
from parikshakai.m3_inputs import Cycle
from parikshakai.replay import _case_cycle, _replay_cycle, count_budget, evaluate_order
from parikshakai.scheduling import Candidate, CostBudget, CountBudget, InfeasibleMandatoryBudget, order, select


def ids(candidates):
    return tuple(candidate.execution_id for candidate in candidates)


def test_empty_zero_and_full_budgets():
    assert order([]) == ()
    assert select([], CostBudget(0)).selected == ()
    assert select([], CountBudget(0)).unselected == ()
    candidates = [Candidate(3, "shared", 0.2, 1), Candidate(2, "shared", 0.6, 2)]
    for empty, full in ((CountBudget(0), CountBudget(2)), (CostBudget(0), CostBudget(3))):
        assert ids(select(candidates, empty).unselected) == (2, 3)
        assert ids(select(candidates, full).selected) == (2, 3)
    assert select(candidates, CountBudget(10)).budget_used == 2


@pytest.mark.parametrize("value", [None, "", float("nan"), float("inf"), -0.01, 1.01, True])
def test_missing_and_invalid_probabilities(value):
    with pytest.raises(ValueError, match="failure probability"):
        Candidate(1, "1", value)


@pytest.mark.parametrize("value", [0, -1, 1.5, float("nan"), float("inf"), "2", True])
def test_invalid_costs(value):
    with pytest.raises(ValueError, match="estimated cost"):
        Candidate(1, "1", 0.2, value)


@pytest.mark.parametrize("limit", [CountBudget, CostBudget])
def test_invalid_budgets(limit):
    for value in [-1, 0.5, True, None]:
        with pytest.raises(ValueError, match="budget"):
            limit(value)


def test_missing_costs_and_duplicate_execution_ids():
    candidate = Candidate(1, "1", 0.2)
    with pytest.raises(ValueError, match="missing estimated cost"):
        select([candidate], CostBudget(0))
    for method in ("shortest", "ratio"):
        with pytest.raises(ValueError, match="missing estimated cost"):
            order([candidate], method=method)
    duplicate = Candidate(1, "other", 0.8)
    with pytest.raises(ValueError, match="duplicate"):
        select([candidate, duplicate], CountBudget(1))
    with pytest.raises(ValueError, match="duplicate"):
        order([candidate, duplicate])


def test_ordering_ties_methods_and_count_optimum():
    candidates = [
        Candidate(10, "shared", 0.6, 3), Candidate(2, "shared", 0.6, 2),
        Candidate(3, "another", 0.2, 1), Candidate(9, "new", 0.5, 2),
    ]
    for method, expected in (
        ("probability", (2, 10, 9, 3)), ("heap", (2, 10, 9, 3)),
        ("shortest", (3, 2, 9, 10)), ("ratio", (2, 9, 3, 10)),
    ):
        assert ids(order(candidates, method=method)) == expected
        assert ids(order(reversed(candidates), method=method)) == expected
    assert order(candidates, method="random", seed=42) == order(reversed(candidates), method="random", seed=42)
    assert order(candidates, method="random", seed=42) != order(candidates, method="random", seed=1)
    assert ids(select(candidates, CountBudget(2)).selected) == (2, 10)
    assert ids(select(candidates, CountBudget(2), method="shortest").selected) == (2, 3)
    assert ids(select(candidates, CountBudget(2), method="heap").selected) == (2, 10)


def test_mandatory_selected_before_allocating_remainder():
    candidates = [Candidate(1, "1", 0.9, 2), Candidate(2, "2", 0.8, 2), Candidate(3, "3", 0.1, 3)]
    result = select(candidates, CountBudget(2), mandatory_ids=[3])
    assert ids(result.selected) == (1, 3)
    assert ids(result.unselected) == (2,)
    result = select(candidates, CostBudget(4), mandatory_ids=[3])
    assert ids(result.selected) == (3,)
    assert result.budget_used == 3
    for budget, required in ((CountBudget(0), 1), (CostBudget(2), 3)):
        with pytest.raises(InfeasibleMandatoryBudget, match="mandatory requirements exceed") as error:
            select(candidates, budget, mandatory_ids=[3])
        assert error.value.required == required
        assert error.value.budget == budget
    with pytest.raises(ValueError, match="unknown mandatory"):
        select(candidates, CountBudget(3), mandatory_ids=[0])


def test_knapsack_beats_greedy_and_enforces_01_membership():
    candidates = [Candidate(1, "1", 0.8, 3), Candidate(2, "2", 0.5, 2), Candidate(3, "3", 0.5, 2)]
    assert ids(select(candidates, CostBudget(4)).selected) == (2, 3)
    greedy = select(candidates, CostBudget(4), method="greedy")
    assert ids(greedy.selected) == (1,)
    assert greedy.budget_used == 3
    assert ids(select(candidates, CostBudget(2)).selected) == (2,)


def test_knapsack_matches_exhaustive_enumeration_with_mandatory_candidates():
    rng = Random(111)
    for _ in range(120):
        candidates = [
            Candidate(key, str(key), rng.choice([0, 0.1, 0.2, 0.4, 1.0]), rng.randrange(1, 9))
            for key in range(rng.randrange(1, 9))
        ]
        mandatory = {0} if rng.randrange(2) else set()
        required_cost = candidates[0].estimated_cost if mandatory else 0
        limit = rng.randrange(required_cost, sum(candidate.estimated_cost for candidate in candidates) + 1)
        feasible = [
            sum(Fraction(candidate.probability) for candidate in subset)
            for count in range(len(candidates) + 1)
            for subset in combinations(candidates, count)
            if mandatory <= set(ids(subset)) and sum(candidate.estimated_cost for candidate in subset) <= limit
        ]
        result = select(candidates, CostBudget(limit), mandatory_ids=mandatory)
        assert result.method == "knapsack"
        assert max(feasible) == sum(Fraction(candidate.probability) for candidate in result.selected)
        assert sum(candidate.estimated_cost for candidate in result.selected) == result.budget_used <= limit
        assert mandatory <= set(ids(result.selected))
        assert set(ids(result.selected)).isdisjoint(ids(result.unselected))
        assert len(result.selected) + len(result.unselected) == len(candidates)
        assert select(reversed(candidates), CostBudget(limit), mandatory_ids=mandatory) == result


def test_large_default_fallback_matches_explicit_greedy():
    candidates = [Candidate(key, str(key), (key % 31) / 30, 100 + key % 3) for key in range(2_000)]
    budget = CostBudget(25_000)
    fallback = select(candidates, budget)
    greedy = select(candidates, budget, method="greedy")
    assert fallback.fallback_reason and "exceed limit" in fallback.fallback_reason
    assert fallback.method == "greedy"
    assert fallback.selected == greedy.selected
    assert fallback.budget_used == greedy.budget_used <= budget.limit


def test_gcd_scaling_and_exact_tiny_probability():
    candidates = [
        Candidate(1, "1", 1, 10**30), Candidate(2, "2", 0, 10**30),
        Candidate(3, "3", 5e-324, 10**30),
    ]
    result = select(candidates, CostBudget(2 * 10**30 + 1))
    assert result.method == "knapsack"
    assert ids(result.selected) == (1, 3)


def test_metrics_calculate_prefixes_ranks_and_apfd():
    ranking = tuple(Candidate(key, str(key), 0.5) for key in (4, 3, 2, 1))
    ranking_metrics, rows = evaluate_order(ranking, {1: 1, 2: 0, 3: 1, 4: 0}, {0: 0, 50: 2, 100: 4})
    assert ranking_metrics == {"candidates": 4, "failures": 2, "first_failure_rank": 2, "apfd_style": 0.375}
    zero, half, full = rows
    assert (zero["recall"], zero["precision"], zero["budget_utilization"]) == (0, None, None)
    assert (half["recall"], half["precision"], half["detected"], half["selected"]) == (0.5, 0.5, 1, 2)
    assert half["first_failure_rank_within_budget"] == 2
    assert (full["recall"], full["precision"], full["budget_utilization"]) == (1, 0.5, 1)
    assert count_budget(9, 10) == 0 and count_budget(19, 30) == 5
    with pytest.raises(ValueError, match="exceeds"):
        evaluate_order(ranking, {1: 1, 2: 0, 3: 1, 4: 0}, {50: 3})
    with pytest.raises(ValueError, match="cover each"):
        evaluate_order(ranking, {1: 1}, {100: 4})


def test_zero_failure_and_empty_cycle_metrics():
    ranking = (Candidate(1, "1", 0.5),)
    metrics, (row,) = evaluate_order(ranking, {1: 0}, {100: 1})
    assert metrics["apfd_style"] is None and metrics["first_failure_rank"] is None
    assert row["recall"] is None and row["precision"] == 0 and row["budget_utilization"] == 1
    metrics, (row,) = evaluate_order((), {}, {100: 0})
    assert metrics["failures"] == 0 and metrics["apfd_style"] is None
    assert row["recall"] is None and row["precision"] is None and row["budget_utilization"] is None


def test_verdicts_reach_evaluation_only_and_case_identity_is_label_independent(monkeypatch):
    from parikshakai.m3_inputs import STRATEGIES

    candidates = (Candidate(3, "cold", 0.5), Candidate(2, "repeat", 0.8), Candidate(1, "repeat", 0.8))
    strategies = dict.fromkeys(STRATEGIES, candidates)
    observed = []
    def capture(items, **params):
        assert all(set(asdict(item)) == {"execution_id", "test_case_id", "probability", "estimated_cost"} for item in items)
        ranking = order(items, **params)
        observed.append(ids(ranking))
        return ranking

    monkeypatch.setattr("parikshakai.replay.order", capture)
    cycle = Cycle(1, strategies, {1: 0, 2: 1, 3: 0})
    changed = Cycle(1, strategies, {1: 1, 2: 0, 3: 1})
    original_results = _replay_cycle(cycle, "execution")
    original_rankings = observed[:]
    observed.clear()
    changed_results = _replay_cycle(changed, "execution")
    assert observed == original_rankings
    assert original_results[-1]["detected"] == 1
    assert changed_results[-1]["detected"] == 2
    collapsed, (repeat,) = _case_cycle(cycle)
    assert ids(collapsed.candidates["constant"]) == (1, 3)
    assert collapsed.verdicts == {1: 1, 3: 0}
    assert repeat["mixed_verdicts"] and repeat["representative_execution_id"] == 1


def test_schedule_cli_accepts_estimates_and_rejects_label_or_missing_score(tmp_path, capsys):
    candidates = tmp_path / "candidates.csv"
    candidates.write_text("execution_id,test_case_id,probability,estimated_cost\n2,new,0.5,1\n1,old,0.8,2\n")
    command = ["schedule", "--candidates", str(candidates)]
    assert main([*command, "--cost-budget", "3", "--order", "shortest"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert [row["execution_id"] for row in result["selected"]] == [2, 1]
    assert result["budget_used"] == 3
    assert main([*command, "--count-budget", "0", "--mandatory", "2"]) == 1
    assert "mandatory requirements exceed" in capsys.readouterr().err
    candidates.write_text("execution_id,test_case_id,probability\n1,old,\n")
    assert main([*command, "--count-budget", "1"]) == 1
    assert "invalid candidate" in capsys.readouterr().err
    candidates.write_text("execution_id,test_case_id,probability,actual_verdict\n1,old,0.8,1\n")
    assert main([*command, "--count-budget", "1"]) == 1
    assert "expected execution_id" in capsys.readouterr().err
