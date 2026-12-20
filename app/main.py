import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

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
from app.insights import router as insights_router
from app.kitchen import router as kitchen_router
from app.live import router as live_router
from app.live import worker
from app.reports import router as reports_router
from app.reservations import router as reservations_router
from app.security import Security
from app.security import router as security_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    resources = Resources(application.state.settings)
    application.state.resources = resources
    logger.info("Application started")
    task = asyncio.create_task(worker(resources))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        application.state.resources = None
        await resources.close()
        logger.info("Application stopped")


def create_app() -> FastAPI:
    settings = Settings()
    configure_logging(settings.log_level)
    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
        swagger_ui_init_oauth={
            "clientId": "smart-cafe-swagger",
            "usePkceWithAuthorizationCodeGrant": True,
        },
    )
    application.state.settings = settings
    register_handlers(application)
    application.add_middleware(Security)
    application.include_router(router)
    application.include_router(employees_router)
    application.include_router(menu_router)
    application.include_router(stock_router)
    application.include_router(orders_router)
    application.include_router(reservations_router)
    application.include_router(kitchen_router)
    application.include_router(live_router)
    application.include_router(reports_router)
    application.include_router(insights_router)
    application.include_router(security_router)
    return application


app = create_app()
