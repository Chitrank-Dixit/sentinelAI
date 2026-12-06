"""FastAPI application factory and Uvicorn entrypoint for SentinelAI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from src.api.routes import router
from src.config import AppConfig
from src.engine.runner import InvestigationRunner
from src.llm.client import DeterministicMockModelClient, ModelClient
from src.logging_config import configure_logging
from src.persistence.database import DatabaseManager, SqlStoreBundle
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.integrations import ModelProviderView


def create_app(
    config: AppConfig | None = None,
    stores: InMemoryStoreBundle | SqlStoreBundle | None = None,
    providers: ProviderRegistry | None = None,
    model: ModelClient | None = None,
) -> FastAPI:
    """Create and wire the FastAPI application."""
    resolved_config = config or AppConfig()
    configure_logging(resolved_config.log_level)

    db_manager: DatabaseManager | None = None
    if stores is not None:
        resolved_stores = stores
    elif resolved_config.database.url == "sqlite+aiosqlite:///:memory:":
        resolved_stores = InMemoryStoreBundle()
    else:
        db_manager = DatabaseManager(
            resolved_config.database.url,
            echo=resolved_config.database.echo,
        )
        resolved_stores = SqlStoreBundle(db_manager)

    resolved_providers = providers or ProviderRegistry.from_config(resolved_config)
    resolved_model = model or DeterministicMockModelClient()
    initial_model_view = ModelProviderView(
        provider=resolved_config.model.provider,
        model_name=resolved_config.model.model_name,
        base_url=resolved_config.model.base_url,
        has_api_key=resolved_config.model.api_key is not None,
        temperature=resolved_config.model.temperature,
        max_tokens=resolved_config.model.max_tokens,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if db_manager is not None:
            await db_manager.init_schema()
        app.state.config = resolved_config
        app.state.stores = resolved_stores
        app.state.providers = resolved_providers
        app.state.model_client = resolved_model
        app.state.model_config_view = initial_model_view
        app.state.runner = InvestigationRunner(
            store=resolved_stores.investigations,
            providers=resolved_providers,
            model=resolved_model,
            limits=resolved_config.limits,
            event_queue_maxsize=resolved_config.event_queue_maxsize,
            event_history_maxsize=resolved_config.event_history_maxsize,
            incident_store=resolved_stores.incidents,
            service_store=resolved_stores.services,
            audit_store=resolved_stores.audit,
        )
        await app.state.runner.recover_interrupted()
        yield
        if db_manager is not None:
            await db_manager.close()

    app = FastAPI(
        title="SentinelAI Investigation Engine",
        version=resolved_config.version,
        lifespan=lifespan,
    )
    app.include_router(router)
    return app


def main() -> None:
    """Run the SentinelAI FastAPI server with Uvicorn."""
    cfg = AppConfig()
    uvicorn.run(
        create_app(cfg),
        host=cfg.host,
        port=cfg.port,
        log_level=cfg.log_level.lower(),
    )


if __name__ == "__main__":
    main()
