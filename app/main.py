import logging
import os
from datetime import UTC, datetime
from typing import Any

import sentry_sdk
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sentry_sdk.integrations.logging import ignore_logger, ignore_logger_for_events
from sentry_sdk.integrations.loguru import LoguruIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
from starlette.status import HTTP_200_OK

from app.controller.offers import offer_router
from app.controller.places import place_router
from app.core.auth import check_token
from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.sentry_privacy import mask_secrets
from app.schemas.domain.common import HealthCheck

settings = get_settings()

origins = ["http://localhost", "http://localhost:8080", "*"]


def custom_generate_unique_id(route: APIRoute) -> str:
    tag = route.tags[0] if route.tags else "default"
    return f"{tag}-{route.name}"


def create_application() -> FastAPI:
    """
    Create base FastAPI app with CORS middlewares and routes loaded
    Returns:
        FastAPI: [description]
    """
    app = FastAPI(debug=settings.APP_DEBUG, openapi_url=settings.APP_API_DOCS,
                  generate_unique_id_function=custom_generate_unique_id,)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["*"],
        max_age=86400,
    )

    app.include_router(offer_router, prefix="/offers", tags=["offer"], dependencies=[Depends(check_token)])
    app.include_router(place_router, prefix="/places", tags=["place"], dependencies=[Depends(check_token)])

    async def _not_found_handler(request: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    async def _conflict_handler(request: Request, exc: ConflictError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    app.add_exception_handler(NotFoundError, _not_found_handler)
    app.add_exception_handler(ConflictError, _conflict_handler)

    return app


# Privacy: offers carry authors' e-mails (request bodies, query results, local variables) and
# requests carry the shared API token (Authorization). Send only what diagnosing a failure needs.
SENTRY_HEADERS = ["content-type", "content-length", "accept", "user-agent", "x-request-id"]
SENTRY_DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "allowlist", "terms": SENTRY_HEADERS}},
    "url_query_params": {"mode": "off"},
    "http_bodies": [],
    "database_query_data": False,
    "gen_ai": {"inputs": False, "outputs": False},
    "stack_frame_variables": False,
}
TRACED_PREFIXES = ("/offers", "/places")  # the API; probes, docs and scanners' paths are not traced
TRACES_RATE = 0.1


def traces_sampler(sampling_context: dict[str, Any]) -> float:
    """Sample API requests only; health probes, docs and unknown paths (scanners) are dropped."""
    scope = sampling_context.get("asgi_scope")
    if not scope:  # not an HTTP request
        return TRACES_RATE
    path = scope.get("path", "")
    return TRACES_RATE if path.startswith(TRACED_PREFIXES) else 0.0


if settings.APP_ENV == "PROD":
    commit = os.getenv("SOURCE_COMMIT")  # set by Coolify ("Include Source Commit in Build")
    # Access-log lines carry the client IP and the request line. Keep them out of breadcrumbs and
    # events too (ignore_logger covers only Sentry Logs).
    ignore_logger_for_events("uvicorn.access")
    ignore_logger("uvicorn.access")
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.APP_ENV.lower(),
        release=f"substio@{commit[:7]}" if commit else None,
        data_collection=SENTRY_DATA_COLLECTION,
        traces_sampler=traces_sampler,
        profile_session_sample_rate=0.1,
        profile_lifecycle="trace",
        before_send=mask_secrets,
        before_send_span=mask_secrets,
        before_breadcrumb=mask_secrets,
        # FastAPI and Starlette integrations are enabled automatically, Loguru is not: without it
        # logger.error() (e.g. an e-mail that was not sent) never reaches Sentry. Errors only.
        integrations=[
            SqlalchemyIntegration(),
            LoguruIntegration(level=None, breadcrumb_level=None, event_level=logging.ERROR),
        ],
    )

# Built after sentry_sdk.init: the FastAPI integration instruments applications created later.
app = create_application()


@app.get("/")
async def read_root():
    return {"Hello": "World!", "Env": settings.APP_ENV, "timestamp": datetime.now(UTC)}


@app.get("/health",
         status_code=HTTP_200_OK,
         tags=["healthcheck"],
         summary="Perform a Health Check",
         response_description="Return HTTP Status Code 200 (OK)"
         )
async def health_check() -> HealthCheck:
    return HealthCheck(status="OK")
