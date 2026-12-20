import asyncio
import os
import unittest
from decimal import Decimal

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from testcontainers.community.postgres import PostgresContainer

from app.auth import Identity, identity
from app.db import Base, Resources
from app.main import create_app
from app.menu.models import (
    Category,
    Dish,
    Ingredient,
    Recipe,
)
from app.stock import Inventory, Operation, change


class StockTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        app = create_app()

        db = Resources.__new__(Resources)

        db.engine = create_async_engine(
            "sqlite+aiosqlite://",
        )

        db.sessions = async_sessionmaker(
            db.engine,
            expire_on_commit=False,
        )

        self.addAsyncCleanup(
            db.engine.dispose,
        )

        async with db.engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
            )

        async with db.uow() as session:
            session.add(
                Category(
                    id=1,
                    name="Coffee",
                ),
            )

            session.add(
                Ingredient(
                    id=1,
                    name="Milk",
                    unit="ml",
                ),
            )

            session.add(
                Ingredient(
                    id=2,
                    name="Beans",
                    unit="g",
                ),
            )

            session.add(
                Dish(
                    name="Latte",
                    category_id=1,
                    minutes=5,
                    price=Decimal(200),
                    recipe=[
                        Recipe(
                            ingredient_id=1,
                            amount=150,
                        ),
                        Recipe(
                            ingredient_id=2,
                            amount=18,
                        ),
                    ],
                ),
            )

        app.state.resources = db

        self.db = db

        self.user = Identity(
            sub="m",
            preferred_username="test",
            cafe_roles={"manager"},
        )

        app.dependency_overrides[identity] = lambda: self.user

        self.c = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        )

        self.addAsyncCleanup(
            self.c.aclose,
        )

    async def move(
        self,
        kind: str,
        amount: str,
        key: int = 1,
    ) -> int:
        response = await self.c.post(
            "/api/stock/movements",
            json={
                "kind": kind,
                "ingredient_id": key,
                "amount": amount,
                "reason": "test",
            },
        )

        return response.status_code

    async def test_stock(self) -> None:
        response = await self.c.get(
            "/api/stock",
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            await self.move("delivery", "450"),
            201,
        )

        self.assertEqual(
            await self.move("delivery", "54", 2),
            201,
        )

        response = await self.c.get(
            "/api/stock/availability",
        )

        self.assertEqual(
            response.json()[0]["portions"],
            3,
        )

        async with self.db.uow() as db:
            row = await db.get(
                Inventory,
                1,
            )

            assert row

            row.reserved = Decimal(150)

        self.assertEqual(
            await self.move("write_off", "301"),
            409,
        )

        self.assertEqual(
            await self.move("adjustment", "-300"),
            201,
        )

        response = await self.c.get(
            "/api/stock/availability",
        )

        self.assertTrue(
            response.json()[0]["stopped"],
        )

        response = await self.c.get(
            "/api/stock/movements",
        )

        self.assertEqual(
            len(response.json()),
            3,
        )

    async def test_stop(self) -> None:
        await self.move("delivery", "450")

        await self.move("delivery", "54", 2)

        for state in (True, False):
            response = await self.c.put(
                "/api/stock/stop/1",
                json={
                    "stopped": state,
                    "reason": "service",
                },
            )

            self.assertEqual(
                response.status_code,
                204,
            )

            response = await self.c.get(
                "/api/stock/availability?only_stopped=true",
            )

            self.assertEqual(
                len(response.json()),
                int(state),
            )

        self.user.cafe_roles = {"waiter"}

        self.assertEqual(
            await self.move("delivery", "1"),
            403,
        )

        response = await self.c.get(
            "/api/stock/movements",
        )

        self.assertEqual(
            response.status_code,
            403,
        )


async def race(url: str) -> None:
    engine = create_async_engine(url)

    sessions = async_sessionmaker(engine)

    user = Identity(
        sub="m",
        preferred_username="manager",
        cafe_roles={"manager"},
    )

    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
            )

        async with sessions.begin() as db:
            item = Ingredient(
                name="Race",
                unit="ml",
            )

            db.add(item)

            await db.flush()

            key = item.id

            await change(
                db,
                user,
                Operation(
                    kind="delivery",
                    ingredient_id=key,
                    amount=Decimal(100),
                    reason="test",
                ),
            )

        async def take() -> int:
            try:
                async with sessions.begin() as db:
                    await change(
                        db,
                        user,
                        Operation(
                            kind="write_off",
                            ingredient_id=key,
                            amount=Decimal(80),
                            reason="test",
                        ),
                    )

                return 201

            except HTTPException as exc:
                return exc.status_code

        results = await asyncio.gather(
            take(),
            take(),
        )

        assert sorted(results) == [201, 409]

        async with sessions.begin() as db:
            row = await db.get(
                Inventory,
                key,
            )

            assert row
            assert row.total == 20

    finally:
        await engine.dispose()


@unittest.skipUnless(
    os.getenv("RUN_DB_TESTS") == "1",
    "Requires Docker",
)
def test_concurrent_write_off() -> None:
    with PostgresContainer(
        "postgres:17-alpine",
        driver="asyncpg",
    ) as pg:
        asyncio.run(
            race(pg.get_connection_url()),
        )
