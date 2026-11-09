"""The middleware every API request goes through, in order (see PIPELINE):

    error_boundary  any failure becomes a JSON error (500s are logged, never shown)
    resolve_route   which route this is (404 / 405 otherwise)
    csrf_guard      changes need the X-Keepsake header, which other sites can't send without a preflight
    authenticate    a valid session for a current family member, unless the route is public
    authorize       admin-only routes need an admin

Each middleware takes the request and `call_next`; the last step calls the route's handler.
"""
from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Any

import auth
from web.http import HttpError, Request, User, error
from web.router import Access, router

Next = Callable[[Request], Any]
Middleware = Callable[[Request, Next], Any]
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def error_boundary(req: Request, call_next: Next):
    try:
        return call_next(req)
    except (HttpError, auth.AuthError) as e:
        return error(e.status, e.msg)
    except Exception:  # noqa: BLE001 - logged, and the user sees a plain message
        traceback.print_exc()
        return error(500, "Something went wrong")


def resolve_route(req: Request, call_next: Next):
    req.route, req.params = router.resolve(req.method, req.path)
    return call_next(req)


def csrf_guard(req: Request, call_next: Next):
    if req.method not in SAFE_METHODS and req.headers.get("x-keepsake") != "1":
        raise HttpError(403, "missing request header")
    return call_next(req)


def authenticate(req: Request, call_next: Next):
    if req.route.access is not Access.PUBLIC:
        req.user = User(**auth.current_user(req.event))
    return call_next(req)


def authorize(req: Request, call_next: Next):
    if req.route.access is Access.ADMIN and not req.user.admin:
        raise HttpError(403, "Only family admins can do that")
    return call_next(req)


PIPELINE: list[Middleware] = [error_boundary, resolve_route, csrf_guard, authenticate, authorize]


def run(req: Request, endpoint: Next, pipeline: list[Middleware] = PIPELINE):
    """Call `endpoint` through the middleware, outermost first."""
    def step(i: int) -> Next:
        if i == len(pipeline):
            return endpoint
        return lambda r: pipeline[i](r, step(i + 1))
    return step(0)(req)
