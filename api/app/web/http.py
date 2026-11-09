"""Requests, responses and HTTP errors (API Gateway HTTP API, payload v2)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from web.router import Route

ADMIN_ROLES = frozenset({"owner", "admin"})


class HttpError(Exception):
    """Stops the request with this status and message (shown to the user, so keep it friendly)."""

    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


@dataclass(frozen=True)
class User:
    """The signed-in person, checked against the household's members on every request."""
    email: str
    household: str
    role: str
    user_id: str | None = None

    @property
    def admin(self) -> bool:
        return self.role in ADMIN_ROLES


@dataclass
class Request:
    event: dict
    method: str
    path: str
    headers: dict[str, str]
    qs: dict[str, str]
    function_arn: str | None = None
    route: Route | None = None
    params: tuple[str, ...] = ()
    user: User | None = None
    _body: Any = field(default=None, repr=False)

    @classmethod
    def from_event(cls, event: dict, context: Any = None) -> Request:
        return cls(event=event, method=event["requestContext"]["http"]["method"], path=event.get("rawPath", ""),
                   headers={k.lower(): v for k, v in (event.get("headers") or {}).items()},
                   qs=event.get("queryStringParameters") or {}, function_arn=getattr(context, "invoked_function_arn", None))

    @property
    def body(self) -> dict:
        """The JSON body (an object), parsed once. Anything else is a 400."""
        if self._body is None:
            raw = self.event.get("body")
            try:
                parsed = json.loads(raw) if raw else {}
            except ValueError:
                raise HttpError(400, "That request wasn't valid JSON") from None
            if not isinstance(parsed, dict):
                raise HttpError(400, "Expected a JSON object")
            self._body = parsed
        return self._body

    # the signed-in user's details (every non-public route has one: see middleware.authenticate)
    def _signed_in(self) -> User:
        if self.user is None:
            raise HttpError(401, "Please sign in")
        return self.user

    @property
    def email(self) -> str:
        return self._signed_in().email

    @property
    def household(self) -> str:
        return self._signed_in().household

    @property
    def role(self) -> str:
        return self._signed_in().role

    @property
    def admin(self) -> bool:
        return self._signed_in().admin

    @property
    def user_id(self) -> str | None:
        return self._signed_in().user_id


@dataclass
class Response:
    status: int = 200
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    cookies: list[str] = field(default_factory=list)

    def to_lambda(self) -> dict:
        out: dict[str, Any] = {"statusCode": self.status,
                               "headers": {"content-type": "application/json", "cache-control": "no-store", **self.headers},
                               "body": json.dumps(self.body, default=str)}
        if self.cookies:
            out["cookies"] = list(self.cookies)
        return out


def json_response(status: int, data: Any, **kw) -> Response:
    return Response(status, data, **kw)


def error(status: int, msg: str) -> Response:
    return Response(status, {"error": msg})
