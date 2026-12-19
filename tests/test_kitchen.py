import asyncio
import os
import unittest
from decimal import Decimal

from httpx import Response
from sqlalchemy import func, select
from testcontainers.community.postgres import PostgresContainer

from app.menu.models import Dish, Recipe, Tag
from app.reservations import OrderEvent, Reservation
from app.stock import Inventory, Movement
from tests import test_reservations as fixtures


class Kitchen(unittest.IsolatedAsyncioTestCase):
    url = "sqlite+aiosqlite://"

    async def asyncSetUp(self) -> None:
        self.f = fixtures.Booking()

        self.f.url = self.url

        self.f.addAsyncCleanup = self.addAsyncCleanup  # type: ignore[method-assign]

        await self.f.asyncSetUp()

        self.c = self.f.c
        self.user = self.f.user

    async def setup_order(self) -> None:
        async with self.f.db.uow() as db:
            db.add(
                Dish(
                    id=2,
                    name="Tea",
                    price=Decimal(50),
                    category_id=1,
                    minutes=2,
                    tags=[Tag(name="bar")],
                    recipe=[
                        Recipe(
                            ingredient_id=1,
                            amount=2,
                        )
                    ],
                )
            )

        self.key = await self.f.draft(2)

        r = await self.f.send(self.key)

        self.assertEqual(r.status_code, 200, r.text)

        r = await self.f.send(
            self.key,
            "items",
            "add",
            version=2,
            dish_id=2,
            quantity=1,
        )

        self.food, self.drink = [
            i["id"] for i in r.json()["items"]
        ]

        self.path = f"kitchen/{self.key}/"

    async def post(
        self,
        route: str,
        version: int,
        token: str,
        **data: object,
    ) -> Response:
        return await self.c.post(
            self.path + route,
            headers={"Idempotency-Key": token},
            json={"version": version, **data},
        )

    async def work(
        self,
        version: int,
        item: int,
        action: str,
    ) -> Response:
        return await self.post(
            "work",
            version,
            str(version),
            item_id=item,
            action=action,
        )

    async def test_service(self) -> None:
        await self.setup_order()

        self.assertEqual(
            (await self.work(3, self.food, "start")).status_code,
            403,
        )

        self.assertEqual(
            (await self.post("complete", 3, "early")).status_code,
            409,
        )

        self.user.cafe_roles = {"cook"}

        self.assertEqual(
            (await self.c.get("kitchen/queue")).json()[0]["item_id"],
            self.food,
        )

        self.assertEqual(
            (await self.work(3, self.drink, "start")).status_code,
            403,
        )

        self.assertEqual(
            (await self.work(3, self.food, "finish")).status_code,
            409,
        )

        first = await self.work(3, self.food, "start")

        self.assertEqual(
            first.json()["status"],
            "cooking",
        )

        self.assertEqual(
            (await self.work(3, self.food, "start")).json(),
            first.json(),
        )

        self.assertEqual(
            (await self.work(4, self.food, "finish")).json()["status"],
            "cooking",
        )

        self.user.cafe_roles = {"barista"}

        self.assertEqual(
            (await self.work(5, self.drink, "start")).status_code,
            200,
        )

        self.assertEqual(
            (await self.work(6, self.drink, "finish")).json()["status"],
            "ready",
        )

        self.user.cafe_roles = {"waiter"}

        self.user.sub = "other"

        self.assertEqual(
            (await self.c.get("kitchen/notifications")).json(),
            [],
        )

        self.assertEqual(
            (await self.post("complete", 7, "out")).status_code,
            404,
        )

        self.user.sub = "w"

        self.assertEqual(
            (await self.c.get("kitchen/notifications")).json()[0]["version"],
            7,
        )

        self.assertEqual(
            (await self.post("complete", 7, "out")).json()["status"],
            "completed",
        )

        self.assertEqual(
            (await self.c.get("kitchen/notifications")).json(),
            [],
        )

        async with self.f.db.uow() as db:
            self.assertEqual(
                await db.scalar(select(func.sum(Inventory.total))),
                24,
            )

            self.assertEqual(
                await db.scalar(select(func.sum(Reservation.amount))),
                0,
            )

            self.assertEqual(
                await db.scalar(select(func.count(Movement.id))),
                3,
            )

    async def test_abort(self) -> None:
        await self.setup_order()

        self.user.cafe_roles = {"cook"}

        await self.work(3, self.food, "start")

        self.assertEqual(
            (
                await self.post(
                    "abort",
                    4,
                    "stop",
                    reason="left",
                )
            ).status_code,
            403,
        )

        self.user.cafe_roles = {"manager"}

        r = await self.post(
            "abort",
            4,
            "stop",
            reason="left",
        )

        self.assertEqual(
            r.json()["status"],
            "cancelled",
        )

        self.assertEqual(
            (await self.c.get("kitchen/queue")).json(),
            [],
        )

        async with self.f.db.uow() as db:
            self.assertEqual(
                await db.scalar(select(func.sum(Inventory.total))),
                26,
            )

            self.assertEqual(
                await db.scalar(select(func.sum(Inventory.reserved))),
                0,
            )

            self.assertEqual(
                await db.scalar(select(func.sum(Reservation.released))),
                2,
            )

    async def race(self) -> None:
        await self.setup_order()

        self.user.cafe_roles = {"manager"}

        replies = await asyncio.gather(
            *(
                self.work(3, self.food, "start")
                for _ in range(10)
            )
        )

        self.assertTrue(
            all(r.status_code == 200 for r in replies)
        )

        async with self.f.db.uow() as db:
            self.assertEqual(
                await db.scalar(select(func.count(Movement.id))),
                2,
            )

            self.assertEqual(
                await db.scalar(select(func.count(OrderEvent.id))),
                3,
            )

    @unittest.skipUnless(
        os.getenv("RUN_DB_TESTS") == "1",
        "Requires Docker",
    )
    async def test_race(self) -> None:
        pg = self.enterContext(
            PostgresContainer(
                "postgres:17-alpine",
                driver="asyncpg",
            )
        )

        await self.f.prepare(
            pg.get_connection_url()
        )

        await self.race()