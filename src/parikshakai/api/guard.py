"""Enforce request bounds before FastAPI reads or validates request JSON."""

from urllib.parse import urlsplit

from starlette.datastructures import Headers

from .config import MAX_BODY
from .errors import ApiError, error_response


class RequestGuard:
    def __init__(self, app, origins):
        self.app = app
        self.origins = origins

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        method = scope["method"]
        try:
            host = urlsplit("//" + headers.get("host", "")).hostname
        except ValueError:
            host = None
        if host not in {"127.0.0.1", "localhost", "::1"}:
            await self.reject(400, "invalid_host", "Use a loopback host.", scope, receive, send)
            return
        if method in {"POST", "DELETE", "PUT", "PATCH"} and headers.get("origin") not in (*self.origins, None):
            await self.reject(403, "origin_forbidden", "The request origin is not configured.", scope, receive, send)
            return
        if method != "POST":
            await self.app(scope, receive, send)
            return
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            await self.reject(415, "unsupported_media_type", "Send application/json.", scope, receive, send)
            return
        length = headers.get("content-length")
        if length is not None and (not length.isascii() or not length.isdigit() or len(length) > 12):
            await self.reject(400, "invalid_length", "Invalid Content-Length.", scope, receive, send)
            return
        if length is not None and int(length) > MAX_BODY:
            await self.reject(413, "request_too_large", "Request exceeds the configured size limit.", scope, receive, send)
            return
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY:
                await self.reject(413, "request_too_large", "Request exceeds the configured size limit.", scope, receive, send)
                return
            body.extend(chunk)
            if not event.get("more_body", False):
                break

        async def buffered():
            nonlocal body
            if body is None:
                return await receive()
            message = {"type": "http.request", "body": bytes(body), "more_body": False}
            body = None
            return message

        await self.app(scope, buffered, send)

    @staticmethod
    async def reject(status, code, message, scope, receive, send):
        await error_response(ApiError(status, code, message))(scope, receive, send)
