"""FastAPI application factory and ASGI entrypoint."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.metrics import MetricsRegistry
from app.core.middleware import RequestContextMiddleware
from app.db.session import DatabaseManager
from app.embeddings import EmbeddingProvider, build_embedding_provider
from app.knowledge.retrieval import VectorRetrievalRepository
from app.providers import ModelProvider, OllamaClient, OllamaProvider
from app.tools import ToolExecutor, ToolRegistry, create_default_registry

logger = logging.getLogger(__name__)


def _build_providers(settings: Settings) -> dict[str, ModelProvider]:
    """Instantiate reusable provider clients managed by the application lifecycle."""
    ollama_client = OllamaClient(
        base_url=settings.ollama_base_url,
        timeout_seconds=settings.ollama_timeout_seconds,
        connect_timeout_seconds=settings.ollama_connect_timeout_seconds,
    )
    return {
        "ollama": OllamaProvider(ollama_client),
    }


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Handle application startup and shutdown lifecycle events."""
    settings: Settings = app.state.settings
    db_manager: DatabaseManager = app.state.db
    providers: dict[str, ModelProvider] = app.state.providers
    embedding_provider: EmbeddingProvider = app.state.embedding_provider
    logger.info(
        "Starting %s v%s (environment=%s, debug=%s)",
        settings.app_name,
        settings.app_version,
        settings.environment,
        settings.debug,
    )
    try:
        yield
    finally:
        for provider in providers.values():
            await provider.close()
        await embedding_provider.close()
        await db_manager.dispose()
        logger.info("Shutting down %s", settings.app_name)


def create_app(
    settings: Settings | None = None,
    *,
    providers: dict[str, ModelProvider] | None = None,
    tool_registry: ToolRegistry | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_repository: VectorRetrievalRepository | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        resolved_settings.log_level,
        log_format=resolved_settings.resolved_log_format(),
    )

    resolved_registry = tool_registry if tool_registry is not None else create_default_registry()
    tool_executor = ToolExecutor(
        resolved_registry,
        default_timeout_seconds=resolved_settings.tool_default_timeout_seconds,
        max_argument_bytes=resolved_settings.tool_max_argument_bytes,
        max_output_bytes=resolved_settings.tool_max_output_bytes,
    )
    resolved_embedding_provider = (
        embedding_provider
        if embedding_provider is not None
        else build_embedding_provider(resolved_settings)
    )

    is_production = resolved_settings.environment == "production"
    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=lifespan,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )
    app.state.settings = resolved_settings
    app.state.metrics = MetricsRegistry()
    app.state.db = DatabaseManager(resolved_settings)
    app.state.providers = (
        providers if providers is not None else _build_providers(resolved_settings)
    )
    app.state.embedding_provider = resolved_embedding_provider
    app.state.vector_repository = vector_repository
    app.state.tool_registry = resolved_registry
    app.state.tool_executor = tool_executor

    app.add_middleware(RequestContextMiddleware)

    if resolved_settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)
    app.include_router(api_router)

    return app


app = create_app()
