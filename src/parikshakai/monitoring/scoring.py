"""Pre-execution schedules and post-execution ranking measurements."""

from .. import ml_runtime

from dataclasses import dataclass
from itertools import groupby

import numpy as np

from ..metrics import evaluate_metrics
from ..scheduling import Candidate, order

BUDGETS = (10, 20, 30, 50)


@dataclass(frozen=True)
class Ranking:
    cycle_id: int
    ranked: tuple[Candidate, ...]
    budgets: dict[int, int]


def rank(cycle_id, rows, probabilities):
    candidates = [Candidate(row["execution_id"], row["test_case_id"], float(score))
                  for row, score in zip(rows, probabilities, strict=True)]
    ranked = tuple(order(candidates))
    return Ranking(cycle_id, ranked, {pct: len(ranked) * pct // 100 for pct in BUDGETS})


def observe(ranking, outcomes):
    if set(outcomes) != {candidate.execution_id for candidate in ranking.ranked}:
        raise ValueError("execution outcomes must cover the entire planned cycle")
    y = [outcomes[candidate.execution_id] for candidate in ranking.ranked]
    p = [candidate.probability for candidate in ranking.ranked]
    if not set(y) <= {0, 1}:
        raise ValueError("invalid verdict")
    failures = sum(y)
    apfd = (1 - sum(i for i, label in enumerate(y, 1) if label) / (len(y) * failures)
            + 1 / (2 * len(y))) if failures else None
    return {"cycle_id": ranking.cycle_id, "outcomes": y, "probabilities": p, "failures": failures,
            "detected": {pct: sum(y[:capacity]) for pct, capacity in ranking.budgets.items()}, "apfd": apfd}


def summarize(observations):
    y = np.asarray([label for cycle in observations for label in cycle["outcomes"]], dtype=int)
    p = np.asarray([probability for cycle in observations for probability in cycle["probabilities"]], dtype=float)
    metrics = evaluate_metrics(y, p, 0.5)
    failures = int(y.sum())
    recall = {str(pct): sum(cycle["detected"][pct] for cycle in observations) / failures if failures else None
              for pct in BUDGETS}
    apfd = [cycle["apfd"] for cycle in observations if cycle["apfd"] is not None]
    return {**{key: metrics.get(key) for key in (
                "prevalence", "average_precision", "roc_auc", "brier_score", "expected_calibration_error",
                "reliability_bins", "limitation")},
            "records": len(y), "failures": failures, "cycles": len(observations), "failure_cycles": len(apfd),
            "recall": recall, "recall20": recall["20"], "apfd": float(np.mean(apfd)) if apfd else None}


def evaluate(rows, probabilities):
    scored = zip(rows, probabilities, strict=True)
    rankings = []
    for cycle_id, items in groupby(scored, key=lambda item: item[0]["cycle_id"]):
        batch, scores = zip(*items, strict=True)
        rankings.append((rank(cycle_id, batch, scores), batch))
    return [observe(ranking, {row["execution_id"]: row["failed"] for row in batch})
            for ranking, batch in rankings]
