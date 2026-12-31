"""One error shape for the whole API: {"error": {"code", "message", "fields"}}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

log = logging.getLogger("business_os")


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.fields = status, code, message, fields or {}


def error_response(status: int, code: str, message: str, fields: dict[str, str] | None = None):
    return JSONResponse(
        {"error": {"code": code, "message": message, "fields": fields or {}}}, status_code=status
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def _app_error(_: Request, exc: AppError):
        return error_response(exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    def _validation(_: Request, exc: RequestValidationError):
        fields = {}
        for err in exc.errors():
            name = ".".join(str(p) for p in err["loc"][1:]) or "body"
            fields[name] = err["msg"].removeprefix("Value error, ")
        return error_response(422, "invalid_input", "Some fields need attention.", fields)

    @app.exception_handler(HTTPException)
    def _http(_: Request, exc: HTTPException):
        code = "not_found" if exc.status_code == 404 else "http_error"
        return error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(OperationalError)
    def _database(_: Request, exc: OperationalError):
        log.error("database unavailable: %s", exc.orig)
        return error_response(
            503, "database_unavailable", "The database can't be reached. Check that it is running."
        )

    @app.exception_handler(Exception)
    def _unexpected(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return error_response(500, "internal_error", "Something failed on the server. See its log.")
