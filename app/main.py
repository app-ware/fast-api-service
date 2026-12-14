"""Application factory for the private iCare writing service.

Routes:
- ``GET  /health``                    liveness only, no credential.
- ``POST /internal/v1/text/assist``   the only business route; Nursery API credential required.

There is no CORS (no browser ever calls this service), and API docs exist only in development.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.assist import ClientDisconnected, generate, run_unless_disconnected
from app.config import Settings, get_settings
from app.errors import AIError
from app.provider import ChatProvider, OpenAICompatibleProvider
from app.schemas import AssistRequest, AssistResponse
from app.security import InternalGuardMiddleware

logger = logging.getLogger("icare_ai")

DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/openapi.json"})


def _error(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, **extra}})


def create_app(settings: Settings | None = None, provider: ChatProvider | None = None) -> FastAPI:
    settings = settings or get_settings()
    docs_enabled = settings.app_env == "development"
    owned_provider = provider is None
    chat_provider: ChatProvider = provider or OpenAICompatibleProvider(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owned_provider and isinstance(chat_provider, OpenAICompatibleProvider):
            await chat_provider.aclose()

    app = FastAPI(
        title="iCare AI writing service (private)",
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )
    public_paths = frozenset({"/health"}) | (DOCS_PATHS if docs_enabled else frozenset())
    app.add_middleware(InternalGuardMiddleware, settings=settings, public_paths=public_paths)

    @app.exception_handler(AIError)
    async def _ai_error(_: Request, exc: AIError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Location and error type only. Never the submitted value (FastAPI's default echoes it back).
        fields = []
        for err in exc.errors():
            loc = list(err.get("loc", ()))
            # Unknown context keys can themselves contain private text.
            if loc[:2] == ["body", "context"]:
                loc = loc[:2]
            fields.append({"loc": loc, "type": err.get("type")})
        return _error(422, "invalid_request", "The request is invalid.", fields=fields)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, "The request could not be handled.")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.error("unexpected_error", extra={"error_type": type(exc).__name__})
        return _error(500, "internal_error", "The writing service failed unexpectedly.")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/internal/v1/text/assist", response_model=AssistResponse)
    async def text_assist(body: AssistRequest, request: Request) -> AssistResponse | Response:
        try:
            return await run_unless_disconnected(
                generate(body, settings, chat_provider), request.is_disconnected
            )
        except ClientDisconnected:
            # Nobody is listening; nothing to return. 499 is the conventional "client closed" status.
            return Response(status_code=499)

    return app
