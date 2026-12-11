"""Select and order pre-execution candidates using only supplied estimates."""

from dataclasses import dataclass
from fractions import Fraction
from heapq import heapify, heappop
from math import gcd, isfinite
from random import Random
from typing import Iterable

ORDER_METHODS = ("probability", "random", "heap", "shortest", "ratio")
EXACT_STATE_LIMIT = 1_000_000


@dataclass(frozen=True, slots=True)
class Candidate:
    execution_id: int
    test_case_id: str
    probability: float
    estimated_cost: int | None = None

    def __post_init__(self) -> None:
        if type(self.execution_id) is not int or self.execution_id < 0:
            raise ValueError("execution ID must be a nonnegative integer")
        if not isinstance(self.test_case_id, str) or not self.test_case_id.strip():
            raise ValueError("test-case ID must be nonempty text")
        if not valid_probability(self.probability):
            raise ValueError(f"execution {self.execution_id}: missing or invalid failure probability")
        if self.estimated_cost is not None and (
            type(self.estimated_cost) is not int or self.estimated_cost <= 0
        ):
            raise ValueError(f"execution {self.execution_id}: estimated cost must be a positive integer")


def valid_probability(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1 and isfinite(value)


@dataclass(frozen=True, slots=True)
class CountBudget:
    limit: int

    def __post_init__(self) -> None:
        _validate_limit(self.limit)


@dataclass(frozen=True, slots=True)
class CostBudget:
    """Limit in the same integer cost units as the supplied estimates."""

    limit: int

    def __post_init__(self) -> None:
        _validate_limit(self.limit)


def _validate_limit(limit: int) -> None:
    if type(limit) is not int or limit < 0:
        raise ValueError("budget must be a nonnegative integer")


class InfeasibleMandatoryBudget(ValueError):
    """The caller must increase the budget or revise mandatory requirements."""

    def __init__(self, required: int, budget: CountBudget | CostBudget):
        self.required = required
        self.budget = budget
        unit = "count" if isinstance(budget, CountBudget) else "cost"
        super().__init__(f"mandatory requirements exceed {unit} budget: require {required}, available {budget.limit}")


@dataclass(frozen=True, slots=True)
class Selection:
    selected: tuple[Candidate, ...]
    unselected: tuple[Candidate, ...]
    budget_used: int
    method: str
    fallback_reason: str | None = None


def _index(candidates: Iterable[Candidate]) -> dict[int, Candidate]:
    by_id = {}
    for candidate in candidates:
        if candidate.execution_id in by_id:
            raise ValueError(f"duplicate execution ID: {candidate.execution_id}")
        by_id[candidate.execution_id] = candidate
    return by_id


def _cost(candidate: Candidate) -> int:
    if candidate.estimated_cost is None:
        raise ValueError(f"execution {candidate.execution_id}: missing estimated cost")
    return candidate.estimated_cost


def _probability_key(candidate: Candidate) -> tuple[float, int]:
    return -candidate.probability, candidate.execution_id


def _ratio_key(candidate: Candidate) -> tuple[Fraction, int]:
    numerator, denominator = candidate.probability.as_integer_ratio()
    ratio = Fraction(-numerator, denominator * _cost(candidate))
    return ratio, candidate.execution_id


def order(candidates: Iterable[Candidate], *, method: str = "probability", seed: int = 0) -> tuple[Candidate, ...]:
    """Order an entire cohort or an already selected subset, preserving membership."""
    by_id = _index(candidates)
    items = by_id.values()
    if method == "probability":
        return tuple(sorted(items, key=_probability_key))
    if method == "random":
        shuffled = sorted(by_id)
        Random(seed).shuffle(shuffled)
        return tuple(by_id[key] for key in shuffled)
    if method == "heap":
        queue = [_probability_key(candidate) for candidate in items]
        heapify(queue)
        return tuple(by_id[heappop(queue)[1]] for _ in range(len(queue)))
    if method == "shortest":
        return tuple(sorted(items, key=lambda candidate: (_cost(candidate), candidate.execution_id)))
    if method == "ratio":
        return tuple(sorted(items, key=_ratio_key))
    raise ValueError(f"unknown ordering method: {method}")


def _greedy(items: list[Candidate], limit: int) -> set[int]:
    chosen = set()
    for candidate in sorted(items, key=_ratio_key):
        cost = _cost(candidate)
        if cost <= limit:
            chosen.add(candidate.execution_id)
            limit -= cost
    return chosen


def _knapsack(items: list[Candidate], limit: int, state_limit: int) -> tuple[set[int], str | None]:
    costs = [_cost(candidate) for candidate in items]
    if sum(costs) <= limit:
        return {candidate.execution_id for candidate in items}, None

    # GCD reduction preserves feasibility. items are already in ascending ID order.
    scale = gcd(*costs)
    capacity = limit // scale
    costs = [cost // scale for cost in costs]
    states = len(items) * (capacity + 1)
    if states > state_limit:
        return _greedy(items, limit), f"{states} knapsack states exceed limit {state_limit}"

    # Scale the supplied binary floats into exact integers for stable sum comparisons.
    ratios = [candidate.probability.as_integer_ratio() for candidate in items]
    denominator = max(denominator for _, denominator in ratios)
    values = [numerator * (denominator // divisor) for numerator, divisor in ratios]
    best = [0] * (capacity + 1)
    stride = (capacity + 8) // 8
    take = bytearray(len(items) * stride)
    for index, (cost, value) in enumerate(zip(costs, values)):
        offset = index * stride
        for remaining in range(capacity, cost - 1, -1):
            proposed = best[remaining - cost] + value
            if proposed > best[remaining]:
                best[remaining] = proposed
                take[offset + remaining // 8] |= 1 << (remaining % 8)

    chosen = set()
    for index in range(len(items) - 1, -1, -1):
        if take[index * stride + capacity // 8] & (1 << (capacity % 8)):
            chosen.add(items[index].execution_id)
            capacity -= costs[index]
    return chosen, None


def select(
    candidates: Iterable[Candidate],
    budget: CountBudget | CostBudget,
    *,
    mandatory_ids: Iterable[int] = (),
    method: str | None = None,
    seed: int = 0,
    exact_state_limit: int = EXACT_STATE_LIMIT,
) -> Selection:
    """Choose membership. Returned partitions are in ascending execution-ID order."""
    by_id = _index(candidates)
    mandatory = set(mandatory_ids)
    if any(type(key) is not int for key in mandatory):
        raise ValueError("mandatory execution IDs must be integers")
    if unknown := mandatory - by_id.keys():
        raise ValueError(f"unknown mandatory execution IDs: {sorted(unknown)}")
    items = sorted(by_id.values(), key=lambda candidate: candidate.execution_id)
    optional = [candidate for candidate in items if candidate.execution_id not in mandatory]
    fallback = None

    if isinstance(budget, CountBudget):
        method = "probability" if method is None else method
        if method not in ORDER_METHODS:
            raise ValueError(f"unknown count selection method: {method}")
        if len(mandatory) > budget.limit:
            raise InfeasibleMandatoryBudget(len(mandatory), budget)
        ranked = order(optional, method=method, seed=seed)
        chosen = {candidate.execution_id for candidate in ranked[:budget.limit - len(mandatory)]}
        used = len(mandatory) + len(chosen)
    elif isinstance(budget, CostBudget):
        method = "knapsack" if method is None else method
        if method not in ("knapsack", "greedy"):
            raise ValueError(f"unknown cost selection method: {method}")
        required = sum(_cost(by_id[key]) for key in mandatory)
        if required > budget.limit:
            raise InfeasibleMandatoryBudget(required, budget)
        remaining = budget.limit - required
        optional = [candidate for candidate in optional if _cost(candidate) <= remaining]
        if method == "greedy":
            chosen = _greedy(optional, remaining)
        else:
            if type(exact_state_limit) is not int or not 1 <= exact_state_limit <= EXACT_STATE_LIMIT:
                raise ValueError(f"exact state limit must be in [1, {EXACT_STATE_LIMIT}]")
            chosen, fallback = _knapsack(optional, remaining, exact_state_limit)
            if fallback:
                method = "greedy"
        used = required + sum(_cost(by_id[key]) for key in chosen)
    else:
        raise ValueError("supply a CountBudget or CostBudget")
    chosen.update(mandatory)
    return Selection(
        tuple(candidate for candidate in items if candidate.execution_id in chosen),
        tuple(candidate for candidate in items if candidate.execution_id not in chosen),
        used, method, fallback,
    )
