"""Adapter from API requests to label-free scheduling and replay evaluation."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.responses import Response

from ..m3_inputs import STRATEGIES
from ..scheduling import Candidate, CostBudget, CountBudget, InfeasibleMandatoryBudget
from ..scheduling.io import schedule
from .errors import ApiError
from .schemas import CustomInput, ReplayInput, ScheduleRequest, ScheduleResult


def check_strategy(strategy):
    if strategy not in STRATEGIES:
        raise ApiError(404, "strategy_not_found", "Frozen prediction strategy was not found.")


def replay_cycle(artifacts, dataset, cycle_id, strategy):
    check_strategy(strategy)
    holdout = artifacts.holdout(dataset)
    for cycle in holdout.cycles:
        if cycle.cycle_id == cycle_id:
            return cycle, holdout.fingerprints
    raise ApiError(404, "cycle_not_found", "Cycle is outside the frozen holdout for this dataset.")


def generate(request: ScheduleRequest, artifacts) -> ScheduleResult:
    budget = (CountBudget if request.budget.kind == "count" else CostBudget)(request.budget.limit)
    analysis = None
    context = {}
    if isinstance(request, ReplayInput):
        cycle, frozen = replay_cycle(artifacts, request.dataset, request.cycle, request.strategy)
        candidates = cycle.candidates[request.strategy]
        fingerprints = {
            key: frozen[key] for key in ("source_sha256", "snapshot_sha256", "features_sha256",
                                         "holdout_predictions_sha256", "selection_sha256")
        }
        fingerprints["bundle_sha256"] = frozen["models"][request.strategy]["bundle_sha256"]
        context = {"dataset": request.dataset, "strategy": request.strategy, "cycle": request.cycle}
    else:
        assert isinstance(request, CustomInput)
        candidates = [Candidate(**item.model_dump()) for item in request.candidates]
        fingerprints = {}

    # Include the entire decision request, excluding the persistence preference.
    decision = request.model_dump(mode="json", exclude={"save"})
    encoded = json.dumps(decision, sort_keys=True, separators=(",", ":")).encode()
    fingerprints["request_sha256"] = hashlib.sha256(encoded).hexdigest()
    try:
        result = schedule(candidates, budget, mandatory_ids=request.mandatory_ids,
                          selection_method=request.selection_method, order_method=request.ordering_method,
                          seed=request.seed)
    except InfeasibleMandatoryBudget as error:
        raise ApiError(409, "infeasible_budget", str(error),
                       {"required": error.required, "available": budget.limit, "kind": request.budget.kind}) from None
    except ValueError as error:
        raise ApiError(422, "invalid_candidates", str(error)) from None

    if isinstance(request, ReplayInput):
        selected = result["selected"]
        observed = sum(cycle.verdicts.values())
        detected_ranks = [rank for rank, item in enumerate(selected, 1) if cycle.verdicts[item["execution_id"]]]
        detected = len(detected_ranks)
        analysis = {
            "scope": "retrospective observed executions", "observed_failures": observed,
            "detected_failures": detected, "recall": detected / observed if observed else None,
            "precision": detected / len(selected) if selected else None,
            "first_failure_rank": next(iter(detected_ranks), None), "observed_verdicts": cycle.verdicts,
        }
    return ScheduleResult(
        mode=request.mode, id=uuid4().hex if request.save else None,
        created_at=datetime.now(UTC).isoformat(), fingerprints=fingerprints, evaluation=analysis,
        budget_utilization=result["budget_used"] / budget.limit if budget.limit else None,
        **context, **result,
    )


def export(result: ScheduleResult, format: str) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="schedule.{format}"', "Cache-Control": "no-store"}
    if format == "json":
        return Response(result.model_dump_json(indent=2), media_type="application/json", headers=headers)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(("status", "rank", "execution_id", "test_case_id", "probability", "estimated_cost", "mandatory"))
    for status, items in (("selected", result.selected), ("deferred", result.unselected)):
        for rank, item in enumerate(items, 1):
            # Spreadsheet programs can interpret certain user-provided IDs as formulas.
            case = item.test_case_id
            if case.startswith(("=", "+", "-", "@")):
                case = "'" + case
            writer.writerow((status, rank if status == "selected" else "", item.execution_id, case,
                             item.probability, item.estimated_cost, item.execution_id in result.mandatory_ids))
    return Response(output.getvalue(), media_type="text/csv", headers=headers)
