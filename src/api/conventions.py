"""Shared API response and error conventions."""

import json

from django.http import HttpResponse


class APIError(Exception):
    def __init__(self, status: int, error: str, detail: str, **extra):
        super().__init__(detail)
        self.status = status
        self.error = error
        self.detail = detail
        self.extra = extra

    def body(self) -> dict:
        return {"status": self.status, "error": self.error, "detail": self.detail, **self.extra}


def not_found(detail: str) -> APIError:
    return APIError(404, "not_found", detail)


def bad_parameter(detail: str) -> APIError:
    return APIError(400, "bad_parameter", detail)


def upstream_error(detail: str) -> APIError:
    return APIError(502, "upstream_error", detail)


def error_response(error: APIError) -> HttpResponse:
    return HttpResponse(
        json.dumps(error.body()), status=error.status, content_type="application/json"
    )
