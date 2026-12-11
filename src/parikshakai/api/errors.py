"""Safe, consistent API errors."""

from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details


def error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={
        "error": {"code": error.code, "message": str(error), "details": error.details},
    })
