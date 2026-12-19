import os
import unittest

from sqlalchemy.orm import Mapped, mapped_column
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core.config import Settings
from app.db import Base, Repository, Resources


class Probe(Base):
    __tablename__ = "probe"

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )


@unittest.skipUnless(
    os.getenv("RUN_DB_TESTS") == "1",
    "Requires Docker",
)
class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_transactions(self) -> None:
        with (
            PostgresContainer(
                "postgres:17-alpine",
                driver="asyncpg",
            ) as pg,
            RedisContainer(
                "redis:7-alpine",
            ) as redis,
        ):
            settings = Settings(
                database_url=pg.get_connection_url(),
                redis_url=(
                    f"redis://{redis.get_container_host_ip()}:"
                    f"{redis.get_exposed_port(6379)}"
                ),
            )

            db = Resources(settings)

            try:
                self.assertTrue(
                    await db.ready(),
                )

                async with db.engine.begin() as conn:
                    await conn.run_sync(
                        Base.metadata.create_all,
                    )

                async with db.uow() as session:
                    repository = Repository(
                        session,
                        Probe,
                    )

                    repository.add(
                        Probe(id=1),
                    )

                with self.assertRaises(ValueError):
                    async with db.uow() as session:
                        repository = Repository(
                            session,
                            Probe,
                        )

                        repository.add(
                            Probe(id=2),
                        )

                        await session.flush()

                        raise ValueError("rollback")

                async with db.uow() as session:
                    repository = Repository(
                        session,
                        Probe,
                    )

                    self.assertIsNotNone(
                        await repository.get(1),
                    )

                    self.assertIsNone(
                        await repository.get(2),
                    )

            finally:
                await db.close()