import asyncio

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings
from app.kitchen import Preparation  # noqa: F401
from app.live import Job  # noqa: F401
from app.menu import models as menu_models  # noqa: F401
from app.models import Base as Base
from app.orders import Shift  # noqa: F401
from app.reservations import Reservation  # noqa: F401
from app.stock import Inventory  # noqa: F401


def migrate(connection: Connection | None = None) -> None:
    context.configure(
        connection=connection,
        url=Settings().database_url,
        target_metadata=Base.metadata,
        literal_binds=connection is None,
    )

    with context.begin_transaction():
        context.run_migrations()


async def online() -> None:
    engine = create_async_engine(Settings().database_url)

    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)

    finally:
        await engine.dispose()


if context.is_offline_mode():
    migrate()
else:
    asyncio.run(online())
