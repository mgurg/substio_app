from datetime import UTC, datetime
from typing import Any

import sentry_sdk
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sentry_sdk.integrations.asgi import SentryAsgiMiddleware
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
from starlette.status import HTTP_200_OK

from app.controller.offers import offer_router
from app.controller.places import place_router
from app.core.auth import check_token
from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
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


app = create_application()


def traces_sampler(sampling_context: dict[str, Any]) -> float:
    """Function to dynamically set Sentry sampling rates"""

    if settings.APP_ENV != "PROD":
        return 0.0

    request_path = sampling_context.get("asgi_scope", {}).get("path")
    if request_path in {"/health", "/metrics", "/docs", "/openapi.json"}:
        return 0.0
    return 0.1


if settings.APP_ENV == "PROD":
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        data_collection={
            "user_info": True,
            "stack_frame_variables": {"mode": "denylist"},
            "database_query_data": False,
            "gen_ai": {"inputs": False, "outputs": False},
        },
        traces_sampler=traces_sampler,
        profile_session_sample_rate=0.1,
        profile_lifecycle="trace",
        integrations=[SqlalchemyIntegration()],
    )
    app.add_middleware(SentryAsgiMiddleware)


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
