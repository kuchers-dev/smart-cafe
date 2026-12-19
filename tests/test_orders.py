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
from app.orders import Order


class Orders(unittest.IsolatedAsyncioTestCase):
    url = "sqlite+aiosqlite://"

    async def asyncSetUp(self) -> None:
        app = create_app()

        db = Resources.__new__(Resources)

        db.engine = create_async_engine(
            self.url,
        )

        self.addAsyncCleanup(
            db.engine.dispose,
        )

        db.sessions = async_sessionmaker(
            db.engine,
            expire_on_commit=False,
        )

        async with db.engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
            )

        app.state.resources = db

        self.user = Identity(
            sub="a",
            preferred_username="a",
            cafe_roles={"waiter"},
        )

        app.dependency_overrides[identity] = lambda: self.user

        self.c = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test/api/",
        )

        self.addAsyncCleanup(
            self.c.aclose,
        )

        self.db = db

    async def test_draft(self) -> None:
        c = self.c

        async with self.db.uow() as db:
            db.add(
                Category(
                    id=1,
                    name="Coffee",
                ),
            )

            db.add(
                Ingredient(
                    id=1,
                    name="Milk",
                    unit="ml",
                ),
            )

            await db.flush()

            db.add(
                Dish(
                    id=1,
                    name="Latte",
                    category_id=1,
                    minutes=3,
                    price=Decimal(200),
                    recipe=[
                        Recipe(
                            ingredient_id=1,
                            amount=150,
                        ),
                    ],
                ),
            )

        line = {
            "dish_id": 1,
            "quantity": 2,
        }

        data = {
            "kind": "hall",
            "table_number": 3,
            "items": [line],
        }

        response = await c.post(
            "orders",
            json=data,
        )

        self.assertEqual(
            response.status_code,
            409,
        )

        self.assertEqual(
            (await c.post("shifts")).status_code,
            201,
        )

        self.assertEqual(
            (await c.post("shifts")).status_code,
            409,
        )

        response = await c.post(
            "orders",
            json=data,
        )

        self.assertEqual(
            response.json()["total"],
            "400.00",
        )

        async with self.db.uow() as db:
            dish = await db.get(
                Dish,
                1,
            )

            part = await db.get(
                Recipe,
                (1, 1),
            )

            assert dish and part

            dish.price = Decimal(300)

            part.amount = Decimal(180)

        edit = {
            **data,
            "version": 1,
            "items": [
                {
                    **line,
                    "id": 1,
                    "quantity": 3,
                },
            ],
        }

        response = await c.put(
            "orders/1",
            json=edit,
        )

        self.assertEqual(
            response.json()["total"],
            "600.00",
        )

        self.assertEqual(
            response.json()["items"][0]["recipe"][0]["amount"],
            "150.000",
        )

        response = await c.put(
            "orders/1",
            json=edit,
        )

        self.assertEqual(
            response.status_code,
            409,
        )

        response = await c.post(
            "orders/1/duplicate",
        )

        copy = response.json()

        self.assertEqual(
            copy["total"],
            "900.00",
        )

        self.assertEqual(
            copy["items"][0]["recipe"][0]["amount"],
            "180.000",
        )

        extra = {
            **edit,
            "version": 2,
            "items": [
                {
                    **line,
                    "id": 1,
                },
                line,
            ],
        }

        response = await c.put(
            "orders/1",
            json=extra,
        )

        self.assertEqual(
            response.json()["total"],
            "1000.00",
        )

        response = await c.put(
            "orders/1",
            json={
                "version": 3,
                "kind": "takeaway",
                "items": [],
            },
        )

        self.assertEqual(
            response.json()["total"],
            "0.00",
        )

        response = await c.get("orders/1")

        self.assertEqual(
            response.json()["items"],
            [],
        )

        self.user.sub = "b"

        self.assertEqual(
            (await c.get("orders/1")).status_code,
            404,
        )

        self.user.cafe_roles = {"manager"}

        self.assertEqual(
            (await c.get("orders/1")).status_code,
            200,
        )

        self.user.sub = "a"

        self.assertEqual(
            (await c.post("shifts/1/close")).status_code,
            200,
        )

        self.assertEqual(
            (await c.get("orders/1")).json()["status"],
            "cancelled",
        )

        self.assertEqual(
            (await c.post("shifts")).status_code,
            201,
        )

    async def test_rules(self) -> None:
        with self.assertRaises(HTTPException):
            Order(
                status="draft",
                version=1,
            ).transition("completed")

        c = self.c

        response = await c.post(
            "orders",
            json={
                "kind": "hall",
                "items": [],
            },
        )

        self.assertEqual(
            response.status_code,
            422,
        )

        self.user.cafe_roles = {"cook"}

        self.assertEqual(
            (await c.post("shifts")).status_code,
            403,
        )

    @unittest.skipUnless(
        os.getenv("RUN_DB_TESTS") == "1",
        "Requires Docker",
    )
    async def test_race(self) -> None:
        with PostgresContainer(
            "postgres:17-alpine",
            driver="asyncpg",
        ) as pg:
            await self.race(
                pg.get_connection_url(),
            )

    async def race(self, url: str) -> None:
        engine = create_async_engine(url)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(
                    Base.metadata.create_all,
                )

            self.db.sessions = async_sessionmaker(
                engine,
                expire_on_commit=False,
            )

            results = await asyncio.gather(
                self.c.post("shifts"),
                self.c.post("shifts"),
            )

            self.assertEqual(
                sorted(
                    response.status_code
                    for response in results
                ),
                [201, 409],
            )

        finally:
            await engine.dispose()