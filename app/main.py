import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router
from app.core.config import Settings
from app.core.errors import register_handlers
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.ready = True

    logger.info("Application started")

    try:
        yield

    finally:
        application.state.ready = False

        logger.info("Application stopped")


def create_app() -> FastAPI:
    settings = Settings()

    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
    )

    register_handlers(application)

    application.include_router(router)

    return application


app = create_app()