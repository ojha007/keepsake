"""Routes: every one is declared with who may call it, so nothing can be added without a decision on access.

    @router.get("/api/items/{item}", access=Access.MEMBER)
    def item_detail(req, item_id): ...

Path placeholders name a kind of ID (see PARAMS); the matched values are passed to the handler in order.
"""
from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from web.http import HttpError


class Access(Enum):
    PUBLIC = "public"   # no sign-in: signing in itself, and shared-album links
    MEMBER = "member"   # anyone in the family (always limited to their own household)
    ADMIN = "admin"     # family admins (role owner or admin)


PARAMS = {  # placeholder -> what it must look like
    "item": r"[0-9a-f]{20}",
    "album": r"[0-9a-f]{12}",
    "person": r"[0-9a-f]{12}",
    "account": r"[a-z0-9-]{1,24}",
    "email": r"[^/]+",
    "token": r"[A-Za-z0-9_-]{20,64}",
    "collection": r"[a-z]{2,12}",
    "trip": r"[0-9a-f]{12}",
}
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def compile_path(path: str) -> re.Pattern:
    def part(m: re.Match) -> str:
        if m.group(1) not in PARAMS:
            raise ValueError(f"unknown path placeholder {{{m.group(1)}}} in {path}")
        return f"({PARAMS[m.group(1)]})"
    return re.compile(_PLACEHOLDER.sub(part, re.escape(path).replace(r"\{", "{").replace(r"\}", "}")))


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    pattern: re.Pattern
    handler: Callable
    access: Access

    def match(self, path: str) -> tuple[str, ...] | None:
        m = self.pattern.fullmatch(path)
        return tuple(urllib.parse.unquote(g) for g in m.groups()) if m else None


class Router:
    def __init__(self) -> None:
        self.routes: list[Route] = []

    def add(self, method: str, path: str, *, access: Access) -> Callable[[Callable], Callable]:
        if not isinstance(access, Access):
            raise TypeError(f"{method} {path}: say who may call it (access=Access.MEMBER, ...)")

        def register(fn: Callable) -> Callable:
            if any(r.method == method and r.path == path for r in self.routes):
                raise ValueError(f"{method} {path} is registered twice")
            self.routes.append(Route(method, path, compile_path(path), fn, access))
            return fn
        return register

    def get(self, path: str, *, access: Access):
        return self.add("GET", path, access=access)

    def post(self, path: str, *, access: Access):
        return self.add("POST", path, access=access)

    def put(self, path: str, *, access: Access):
        return self.add("PUT", path, access=access)

    def patch(self, path: str, *, access: Access):
        return self.add("PATCH", path, access=access)

    def delete(self, path: str, *, access: Access):
        return self.add("DELETE", path, access=access)

    def resolve(self, method: str, path: str) -> tuple[Route, tuple[str, ...]]:
        allowed = False
        for r in self.routes:
            params = r.match(path)
            if params is None:
                continue
            if r.method == method:
                return r, params
            allowed = True
        raise HttpError(405 if allowed else 404, "not allowed" if allowed else "not found")


router = Router()  # the app's routes register here (routes/*.py)
