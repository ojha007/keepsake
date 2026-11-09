"""Keepsake web API: the Lambda entry point (API Gateway HTTP API, payload v2; CloudFront serves it at /api).

    web/        requests, responses, routing, and the middleware every request goes through
                (errors -> routing -> CSRF -> sign-in -> admin check)
    routes/     the endpoints, one module per area, each declaring who may call it
    services/   the rules they apply (ownership, photo cards, places, media types, accounts, queues)
    background  jobs by name (EventBridge schedules call this Lambda; queued jobs run in worker.py)

Every route is registered with an explicit Access level; tests check that each non-public one refuses requests
without a valid session, so a new route can't be left open by accident.
"""
from __future__ import annotations

import background
import routes  # noqa: F401 - registers every route on web.router.router
from web.app import handle


def handler(event, context=None):
    if "job" in event:  # a schedule (EventBridge) calling with {"job": ...}
        return background.run(event)
    return handle(event, context)
