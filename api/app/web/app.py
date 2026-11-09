"""Turns an API Gateway event into a response: middleware, then the route's handler."""
from __future__ import annotations

from typing import Any

from web import middleware
from web.http import Request, Response

SECURITY_HEADERS = {"x-content-type-options": "nosniff"}


def _call_handler(req: Request) -> Any:
    return req.route.handler(req, *req.params)


def _to_lambda(result: Any) -> dict:
    if isinstance(result, Response):
        out = result.to_lambda()
    elif isinstance(result, dict) and "statusCode" in result:  # already a Lambda response (sign-in redirects)
        out = result
    else:
        out = Response(200, result).to_lambda()
    out["headers"] = {**SECURITY_HEADERS, **(out.get("headers") or {})}
    return out


def handle(event: dict, context: Any = None) -> dict:
    return _to_lambda(middleware.run(Request.from_event(event, context), _call_handler))
