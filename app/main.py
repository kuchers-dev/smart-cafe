import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.employees import router as employees_router
from app.api.health import router
from app.api.menu import router as menu_router
from app.api.orders import router as orders_router
from app.api.stock import router as stock_router
from app.core.config import Settings
from app.core.errors import register_handlers
from app.core.logging import configure_logging
from app.db import Resources
from app.kitchen import router as kitchen_router
from app.reservations import router as reservations_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    resources = Resources(application.state.settings)

    application.state.resources = resources

    logger.info("Application started")

    try:
        yield

    finally:
        application.state.resources = None
        await resources.close()
        logger.info("Application stopped")


def create_app() -> FastAPI:
    settings = Settings()

    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        swagger_ui_init_oauth={
            "clientId": "smart-cafe-swagger",
            "usePkceWithAuthorizationCodeGrant": True,
        },
    )

    application.state.settings = settings

    register_handlers(application)

    application.include_router(router)
    application.include_router(employees_router)
    application.include_router(menu_router)
    application.include_router(stock_router)
    application.include_router(orders_router)
    application.include_router(reservations_router)
    application.include_router(kitchen_router)

    return application


app = create_app()