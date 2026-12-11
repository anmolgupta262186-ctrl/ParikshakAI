"""Local FastAPI factory. Start with uvicorn using a loopback bind."""

from .. import ml_runtime

import logging
import sqlite3

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from .artifacts import ARTIFACT_ERRORS, Artifacts, unavailable
from .config import Settings
from .errors import ApiError, error_response
from .guard import RequestGuard
from .monitoring import make_router as make_monitoring_router
from .persistence import ScheduleStore
from .registry import MlflowException, Registry, metadata_unavailable
from .routes import make_router

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="ParikshakAI", version="1.0.0")
    artifacts = Artifacts(settings)
    registry = Registry(settings.tracking_uri)
    app.include_router(make_router(settings, artifacts, registry, ScheduleStore(settings.database)))
    app.include_router(make_monitoring_router(artifacts, registry, settings.database))
    app.add_middleware(RequestGuard, origins=settings.origins)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins),
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"],
                       expose_headers=["Content-Disposition"])

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, error: ApiError):
        return error_response(error)

    @app.exception_handler(RequestValidationError)
    async def handle_invalid(_request: Request, error: RequestValidationError):
        details = [{"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
                   for item in error.errors()[:20]]
        return error_response(ApiError(422, "validation_error", "The request is invalid.", details))

    @app.exception_handler(HTTPException)
    async def handle_http(_request: Request, error: HTTPException):
        return error_response(ApiError(error.status_code, "http_error",
                                       "No matching endpoint or method." if error.status_code in (404, 405)
                                       else "The HTTP request could not be processed."))

    @app.exception_handler(MlflowException)
    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(sqlite3.OperationalError)
    async def handle_tracking_error(_request: Request, error: Exception):
        code = getattr(error, "error_code", None)
        if code in {"RESOURCE_DOES_NOT_EXIST", "NOT_FOUND"}:
            return error_response(ApiError(404, "tracking_record_not_found", "MLflow record was not found."))
        if code == "INVALID_PARAMETER_VALUE":
            return error_response(ApiError(422, "invalid_tracking_query", "MLflow rejected the metadata query."))
        return error_response(metadata_unavailable())

    async def handle_bad_artifact(_request: Request, _error: Exception):
        return error_response(unavailable())

    for error_type in ARTIFACT_ERRORS:
        if error_type not in app.exception_handlers:
            app.add_exception_handler(error_type, handle_bad_artifact)

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, error: Exception):
        logger.error("Unexpected API failure (%s)", type(error).__name__)
        return error_response(ApiError(500, "internal_error", "The request could not be completed."))

    return app
