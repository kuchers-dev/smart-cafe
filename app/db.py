import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings


class Base(DeclarativeBase):
    pass


class Repository[T: Base]:
    def __init__(
        self,
        session: AsyncSession,
        model: type[T],
    ) -> None:
        self.session = session
        self.model = model

    def add(self, item: T) -> None:
        self.session.add(item)

    async def get(self, key: int) -> T | None:
        return await self.session.get(
            self.model,
            key,
        )


class Resources:
    def __init__(self, settings: Settings) -> None:
        self.engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=3,
        )

        self.sessions = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

        self.redis = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    @asynccontextmanager
    async def uow(self) -> AsyncIterator[AsyncSession]:
        async with self.sessions.begin() as session:
            yield session

    async def ready(self) -> bool:
        try:
            async with asyncio.timeout(3):
                async with self.engine.connect() as conn:
                    await conn.execute(
                        text("SELECT 1"),
                    )

                await self.redis.ping()  # type: ignore[misc]

            return True

        except Exception:
            return False

    async def close(self) -> None:
        try:
            await self.redis.aclose()

        finally:
            await self.engine.dispose()
