"""Schedule CSV and JSON interchange for the CLI."""

import csv
import json
from dataclasses import asdict
from math import fsum
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import Candidate, CostBudget, CountBudget, order, select


def read_candidates(path: Path) -> list[Candidate]:
    required = {"execution_id", "test_case_id", "probability"}
    allowed = required | {"estimated_cost"}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        if len(set(columns)) != len(columns) or not required <= set(columns) <= allowed:
            raise ValueError(f"{path}: expected execution_id,test_case_id,probability and optional estimated_cost")
        candidates = []
        for row in reader:
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("wrong candidate field count")
                cost = row.get("estimated_cost")
                candidates.append(Candidate(
                    int(row["execution_id"]), row["test_case_id"], float(row["probability"]),
                    int(cost) if cost else None,
                ))
            except ValueError as error:
                raise ValueError(f"{path}:{reader.line_num}: invalid candidate ({error})") from error
    return candidates


def schedule(
    candidates: list[Candidate], budget: CountBudget | CostBudget, *, mandatory_ids: list[int],
    selection_method: str | None, order_method: str, seed: int,
) -> dict:
    selection = select(candidates, budget, mandatory_ids=mandatory_ids, method=selection_method, seed=seed)
    ordered = order(selection.selected, method=order_method, seed=seed)
    return {
        "budget_kind": "count" if isinstance(budget, CountBudget) else "cost",
        "budget_limit": budget.limit, "budget_used": selection.budget_used,
        "selection_method": selection.method, "requested_selection_method": selection_method,
        "ordering_method": order_method, "seed": seed, "fallback_reason": selection.fallback_reason,
        "mandatory_ids": sorted(set(mandatory_ids)),
        "expected_failing_executions": fsum(item.probability for item in ordered),
        "selected": [asdict(item) for item in ordered],
        "unselected": [asdict(item) for item in selection.unselected],
    }


def emit_schedule(result: dict, output: Path | None) -> None:
    payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if output is None:
        print(payload, end="")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=output.parent, suffix=".tmp", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(payload)
            stream.close()
            staged.replace(output)
        finally:
            staged.unlink(missing_ok=True)
