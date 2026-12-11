"""Bounded reads of persisted M7 evidence and MLflow alias metadata."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Query
from mlflow.exceptions import MlflowException
from sqlalchemy.exc import SQLAlchemyError

from ..monitoring.lifecycle import REPLAY
from ..monitoring.store import AdaptiveStore
from .errors import ApiError
from .routes import Limit, Offset
from .schemas import Identifier

ROUTES = {
    "summary": "monitoring", "drift": "drift", "performance": "performance",
    "retraining": "retraining", "candidates": "candidate", "lifecycle": "lifecycle",
    "comparison": "comparison",
}
Namespace = Annotated[str, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
AliasLimit = Annotated[int, Query(ge=1, le=20)]


def make_router(artifacts, registry, database):
    router = APIRouter(prefix="/api/v1/datasets/{dataset}/monitoring", tags=["monitoring"])
    store = AdaptiveStore(database)

    def reader(kind):
        def read(dataset: Identifier, offset: Offset = 0, limit: Limit = 25,
                 namespace: Namespace | None = None):
            artifacts.source(dataset)
            try:
                return store.page(dataset, kind, offset, limit, namespace=namespace)
            except (OSError, sqlite3.Error, ValueError):
                raise ApiError(503, "monitoring_unavailable", "Local monitoring data is unavailable.") from None
        return read

    for route, kind in ROUTES.items():
        router.add_api_route(f"/{route}", reader(kind), methods=["GET"], name=f"monitoring_{route}")

    @router.get("/active")
    def active(dataset: Identifier, offset: Offset = 0, limit: AliasLimit = 10):
        artifacts.source(dataset)
        try:
            streams, total = store.streams(dataset, offset, limit)
        except (OSError, sqlite3.Error, ValueError):
            raise ApiError(503, "monitoring_unavailable", "Local monitoring data is unavailable.") from None
        items = []
        for stream in streams:
            event = stream["payload"]
            name, alias = event["model"], event["alias"]
            previous = stream["previous_transition"]
            item = {"namespace": stream["namespace"], "policy": stream["strategy"],
                    "origin": stream["stream_origin"], "name": name, "alias": alias, "status": "unavailable",
                    "version": None, "strategy": None,
                    "previous_version": previous["source_version"] if previous else None,
                    "replay_complete": stream["has_comparison"] if stream["stream_origin"] == REPLAY else None}
            try:
                version = registry.tracking_store().client.get_model_version_by_alias(name, alias)
            except (ApiError, MlflowException, SQLAlchemyError, OSError):
                pass
            else:
                expected = previous["target_version"] if previous else None
                current = str(version.version)
                item.update(version=current, strategy=version.tags.get("parikshakai.strategy"),
                            status="resolved" if current == expected and event["status"] in {"committed", "aborted"}
                            else "reconciliation_required")
            items.append(item)
        return {"items": items, "status": "available" if items else "unavailable", "total": total,
                "offset": offset, "limit": limit}

    return router
