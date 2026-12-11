"""Version one HTTP routes."""

from dataclasses import asdict
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Response
from fastapi.responses import JSONResponse

from ..m3_inputs import STRATEGIES
from .artifacts import ARTIFACT_ERRORS, REPORTS, feature_contract
from .config import ALIASES, COST_ORDERS, COST_SELECTIONS, COUNT_ORDERS, MAX_BODY, MAX_CANDIDATES, MAX_PAGE
from .errors import ApiError
from .schedules import check_strategy, export, generate, replay_cycle
from .schemas import Identifier, ScheduleRequest, ScheduleResult

Offset = Annotated[int, Query(ge=0, le=10_000_000)]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE)]
Cycle = Annotated[int, Path(gt=0, le=2**31 - 1)]
RecordId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]
ExperimentId = Annotated[str, Path(pattern=r"^[0-9]{1,18}$")]
ExportFormat = Literal["json", "csv"]


def page(items, offset, limit):
    return {"items": items[offset:offset + limit], "total": len(items), "offset": offset, "limit": limit}


def make_router(settings, artifacts, registry, schedules):
    router = APIRouter(prefix="/api/v1")

    def demo_report():
        if settings.demo is None:
            raise ApiError(404, "demo_disabled", "Offline demonstration mode is disabled.")
        path = settings.demo / "evidence.json"
        try:
            report = artifacts.cached(("demo",), [path], lambda: json.loads(path.read_text(encoding="utf-8")))
            if report["origin"] != "generated-fixture" or len(report["runs"]) != 2:
                raise ValueError("invalid demonstration data")
        except (*ARTIFACT_ERRORS, ApiError):
            raise ApiError(503, "demo_unavailable", "Generate offline demonstration evidence first.") from None
        return report

    @router.get("/demo", tags=["system"])
    def demo():
        return demo_report()

    @router.get("/health/live", tags=["system"])
    def live():
        return {"status": "alive"}

    @router.get("/health/ready", tags=["system"], responses={503: {"description": "Required artifacts unavailable"}})
    def ready():
        if settings.demo:
            try:
                demo_report()
            except ApiError:
                return JSONResponse({"status": "degraded", "datasets": {}, "mode": "demo"}, status_code=503)
            return {"status": "ready", "datasets": {}, "mode": "demo"}
        checks = {}
        for dataset in artifacts.config.datasets:
            try:
                artifacts.quality(dataset)
                metrics = artifacts.m2_metrics(dataset)
                benchmark = artifacts.m3_summary(dataset)
                holdout = artifacts.holdout(dataset)
                if not (metrics["holdout"] == benchmark["cohort"] == holdout.fingerprints["holdout"]):
                    raise ValueError("inconsistent frozen holdout cohort")
            except (*ARTIFACT_ERRORS, ApiError):
                checks[dataset] = "unavailable"
            else:
                checks[dataset] = "ready"
        completed = all(status == "ready" for status in checks.values())
        return JSONResponse({"status": "ready" if completed else "degraded", "datasets": checks},
                            status_code=200 if completed else 503)

    @router.get("/config", tags=["system"])
    def config():
        return {
            "api_version": "v1", "modes": ["custom"] if settings.demo else ["historical", "custom"],
            "historical_budget_kinds": ["count"], "custom_budget_kinds": ["count", "cost"],
            "count_ordering_methods": COUNT_ORDERS, "cost_ordering_methods": COST_ORDERS,
            "cost_selection_methods": COST_SELECTIONS, "strategies": STRATEGIES,
            "max_candidates": MAX_CANDIDATES, "max_body_bytes": MAX_BODY, "max_page_size": MAX_PAGE,
            "registry_aliases": ALIASES, "mlflow_ui": settings.mlflow_ui,
        }

    @router.get("/datasets", tags=["datasets"])
    def datasets():
        return artifacts.datasets()

    @router.get("/datasets/{dataset}/quality", tags=["datasets"])
    def quality(dataset: Identifier):
        return artifacts.quality(dataset)

    @router.get("/datasets/{dataset}/partitions", tags=["datasets"])
    def partitions(dataset: Identifier):
        return artifacts.quality(dataset)["split"]

    @router.get("/datasets/{dataset}/provenance", tags=["datasets"])
    def provenance(dataset: Identifier):
        quality_report = artifacts.quality(dataset)
        return {"source": asdict(artifacts.source(dataset)), "raw_records": quality_report["raw_records"],
                "accepted_records": quality_report["accepted_records"],
                "published_count_delta": quality_report["published_count_delta"]}

    @router.get("/features", tags=["datasets"])
    def features():
        return feature_contract()

    @router.get("/benchmarks", tags=["benchmarks"])
    def benchmarks():
        return {"datasets": artifacts.datasets(), "strategies": STRATEGIES, "reports": list(REPORTS),
                "scope": "retrospective ABB holdout with execution-count budgets"}

    @router.get("/benchmarks/scalability", tags=["benchmarks"])
    def scalability():
        return {"scope": "synthetic scheduler scalability", "latency_unit": "milliseconds",
                "items": artifacts.scalability()}

    @router.get("/datasets/{dataset}/models", tags=["benchmarks"])
    def models(dataset: Identifier):
        return artifacts.m2_metrics(dataset)

    @router.get("/datasets/{dataset}/benchmarks", tags=["benchmarks"])
    def benchmark(dataset: Identifier):
        return artifacts.m3_summary(dataset)

    @router.get("/datasets/{dataset}/benchmarks/{report}", tags=["benchmarks"])
    def benchmark_rows(dataset: Identifier, report: Identifier, offset: Offset = 0, limit: Limit = 50,
                       strategy: Identifier | None = None, cycle: Annotated[int | None, Query(gt=0)] = None):
        if report not in REPORTS:
            raise ApiError(404, "report_not_found", "Benchmark report was not found.")
        if strategy is not None and strategy != "random":
            check_strategy(strategy)
        items = artifacts.rows(dataset, report)
        filtered = [row for row in items if (strategy is None or row.get("strategy") == strategy)
                    and (cycle is None or row.get("cycle_id") == cycle)]
        return page(filtered, offset, limit)

    @router.get("/datasets/{dataset}/cycles", tags=["scheduling"])
    def cycles(dataset: Identifier, offset: Offset = 0, limit: Limit = 50):
        holdout = artifacts.holdout(dataset)
        items = [{"cycle": cycle.cycle_id, "candidate_count": len(cycle.candidates[STRATEGIES[0]])}
                 for cycle in holdout.cycles]
        return {**page(items, offset, limit), "strategies": STRATEGIES, "scope": "frozen holdout"}

    @router.get("/datasets/{dataset}/cycles/{cycle}/candidates", tags=["scheduling"])
    def candidates(dataset: Identifier, cycle: Cycle, strategy: Identifier, offset: Offset = 0, limit: Limit = 50):
        frozen, _ = replay_cycle(artifacts, dataset, cycle, strategy)
        return page(frozen.candidates[strategy], offset, limit)

    @router.post("/schedules", tags=["scheduling"], response_model=ScheduleResult)
    def create_schedule(request: ScheduleRequest):
        result = generate(request, artifacts)
        if request.save:
            schedules.save(request, result)
        return result

    @router.post("/schedules/export", tags=["scheduling"])
    def export_schedule(request: ScheduleRequest, format: ExportFormat = "json"):
        return export(generate(request.model_copy(update={"save": False}), artifacts), format)

    @router.get("/schedules", tags=["scheduling"])
    def schedule_history(offset: Offset = 0, limit: Limit = 50):
        return schedules.list(offset, limit)

    @router.get("/schedules/{schedule_id}", tags=["scheduling"], response_model=ScheduleResult)
    def saved_schedule(schedule_id: RecordId):
        return schedules.get(schedule_id)

    @router.get("/schedules/{schedule_id}/export", tags=["scheduling"])
    def export_saved_schedule(schedule_id: RecordId, format: ExportFormat = "json"):
        return export(schedules.get(schedule_id), format)

    @router.delete("/schedules/{schedule_id}", tags=["scheduling"], status_code=204)
    def delete_schedule(schedule_id: RecordId):
        schedules.delete(schedule_id)
        return Response(status_code=204)

    @router.get("/tracking/experiments", tags=["registry"])
    def experiments():
        return registry.experiments()

    @router.get("/tracking/experiments/{experiment_id}/runs", tags=["registry"])
    def runs(experiment_id: ExperimentId, limit: Limit = 50,
             token: Annotated[str | None, Query(max_length=1024)] = None):
        return registry.runs(experiment_id, limit, token)

    @router.get("/tracking/runs/{run_id}", tags=["registry"])
    def run(run_id: RecordId):
        return registry.run(run_id)

    @router.get("/registry/{dataset}/versions", tags=["registry"])
    def versions(dataset: Identifier):
        artifacts.source(dataset)
        return registry.versions(dataset)

    @router.get("/registry/{dataset}/aliases/{alias}", tags=["registry"])
    def resolve_alias(dataset: Identifier, alias: Identifier):
        artifacts.source(dataset)
        return registry.alias(dataset, alias)

    @router.get("/lineage/pipeline", tags=["lineage"])
    def lineage():
        return artifacts.lineage()

    return router
