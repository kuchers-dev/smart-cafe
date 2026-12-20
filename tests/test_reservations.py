import asyncio
import os
import unittest
from decimal import Decimal

from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from app.auth import Identity, identity
from app.db import Base, Resources
from app.main import create_app
from app.menu.models import Category, Dish, Ingredient, Recipe
from app.reservations import OrderEvent, Reservation
from app.stock import Inventory, Stop


class Booking(unittest.IsolatedAsyncioTestCase):
    url = "sqlite+aiosqlite://"

    async def asyncSetUp(self) -> None:
        app = create_app()

        self.user = Identity(sub="w", preferred_username="w", cafe_roles={"waiter"})

        app.dependency_overrides[identity] = lambda: self.user

        self.db = Resources.__new__(Resources)
        app.state.resources = self.db

        self.c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/")

        self.addAsyncCleanup(self.c.aclose)

        await self.prepare(self.url)

    async def prepare(self, url: str) -> None:
        engine = create_async_engine(url)

        self.addAsyncCleanup(engine.dispose)

        self.db.sessions = async_sessionmaker(engine, expire_on_commit=False)

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with self.db.uow() as db:
            db.add(Category(id=1, name="Coffee"))

            for key in (1, 2):
                db.add(Ingredient(id=key, name=str(key), unit="g"))

            await db.flush()

            for key in (1, 2):
                db.add(Inventory(ingredient_id=key, total=Decimal(key * 10)))

            db.add(
                Dish(
                    id=1,
                    name="Test",
                    price=Decimal(100),
                    category_id=1,
                    minutes=1,
                    recipe=[Recipe(ingredient_id=i, amount=1) for i in (1, 2)],
                )
            )

        self.assertEqual((await self.c.post("shifts")).status_code, 201)

    async def draft(self, n: int = 1) -> int:
        r = await self.c.post(
            "orders", json={"kind": "takeaway", "items": [{"dish_id": 1, "quantity": n}]}
        )

        return int(r.json()["id"])

    async def send(
        self, key: int, action: str = "confirm", token: str = "x", **body: object
    ) -> Response:
        return await self.c.post(
            f"orders/{key}/{action}",
            headers={"Idempotency-Key": token},
            json={"version": 1, **body},
        )

    async def test_cycle(self) -> None:
        key = await self.draft(2)

        r = await self.send(key)

        self.assertEqual(r.status_code, 200, r.text)

        self.assertEqual((await self.send(key)).json(), r.json())

        self.assertEqual((await self.send(key, version=2)).status_code, 409)

        r = await self.send(key, "items", "add", version=2, dish_id=1, quantity=3)

        self.assertEqual(r.json()["total"], "500.00")

        item = r.json()["items"][0]["id"]

        r = await self.send(key, "cancel", "part", version=3, item_id=item, reason="changed")

        self.assertEqual(r.json()["total"], "300.00")

        self.assertEqual((await self.c.get("stock")).json()[0]["reserved"], "3.000")

        for _ in range(2):
            r = await self.send(key, "cancel", "all", version=4, reason="left")

            self.assertEqual(r.json()["status"], "cancelled")

        async with self.db.uow() as db:
            self.assertEqual(await db.scalar(select(func.sum(Inventory.reserved))), 0)

            self.assertEqual(await db.scalar(select(func.sum(Reservation.released))), 10)

            self.assertEqual(await db.scalar(select(func.count(OrderEvent.id))), 4)

    async def test_rejections(self) -> None:
        key = await self.draft(11)

        r = await self.send(key)

        self.assertEqual(r.status_code, 409)

        self.assertEqual(r.json()["error"]["shortages"][0]["need"], "11.000")

        self.assertEqual((await self.c.get(f"orders/{key}")).json()["status"], "draft")

        async with self.db.uow() as db:
            self.assertEqual(await db.scalar(select(func.sum(Inventory.reserved))), 0)

            db.add(Stop(dish_id=1, reason="test"))

        self.assertIn("stopped", (await self.send(key)).json()["error"])

        self.user.sub = "other"

        self.assertEqual((await self.send(key)).status_code, 404)

        self.user.cafe_roles = {"manager"}

        self.assertEqual((await self.send(key, "cancel", "c", reason="test")).status_code, 200)

    async def race(self) -> None:
        ids = [await self.draft() for _ in range(100)]

        results = await asyncio.gather(*(self.send(i) for i in ids))

        codes = [r.status_code for r in results]

        self.assertEqual((codes.count(200), codes.count(409)), (10, 90))

        async with self.db.uow() as db:
            self.assertEqual(await db.scalar(select(func.count(OrderEvent.id))), 10)

            self.assertEqual(await db.scalar(select(func.sum(Reservation.amount))), 20)

            self.assertEqual(await db.scalar(select(func.sum(Inventory.reserved))), 20)

    @unittest.skipUnless(os.getenv("RUN_DB_TESTS") == "1", "Requires Docker")
    async def test_race(self) -> None:
        pg = PostgresContainer("postgres:17-alpine", driver="asyncpg")

        self.enterContext(pg)

        await self.prepare(pg.get_connection_url())

        await self.race()
