import csv
import os
import unittest
from datetime import datetime, timedelta
from io import StringIO

from httpx import Response
from sqlalchemy import update
from testcontainers.community.postgres import PostgresContainer

from app.menu.models import Dish
from app.reports import MSK, SQL, cell
from app.reservations import OrderEvent
from tests import test_kitchen


class Reports(unittest.IsolatedAsyncioTestCase):
    async def setup_data(self, url: str) -> None:
        self.k = test_kitchen.Kitchen()

        self.k.url = url

        self.k.addAsyncCleanup = self.addAsyncCleanup  # type: ignore[method-assign]

        await self.k.asyncSetUp()

        day = datetime.now(MSK).date().isoformat()

        self.params = {
            "date_from": day,
            "date_to": day,
        }

    async def get(self, kind: str, **params: str) -> Response:
        return await self.k.c.get(
            "reports/" + kind,
            params={
                **self.params,
                **params,
            },
        )

    async def test_access(self) -> None:
        await self.setup_data("sqlite+aiosqlite://")

        self.assertEqual(
            (await self.get("summary")).status_code,
            403,
        )

        self.assertEqual(
            (await self.get("orders", format="csv")).status_code,
            403,
        )

        self.k.user.cafe_roles = {"admin"}

        self.assertEqual(
            (await self.get("unknown")).status_code,
            422,
        )

        self.assertEqual(
            (await self.get("daily", date_to="2000-01-01")).status_code,
            422,
        )

        self.assertEqual(
            (await self.get("daily", shift_id="0")).status_code,
            422,
        )

        self.assertEqual(
            cell(" =1+1"),
            "' =1+1",
        )

    async def scenario(self, url: str) -> None:
        await self.setup_data(url)

        k = self.k

        await k.setup_order()

        k.user.cafe_roles = {"manager"}

        for version, item, action in [
            (3, k.food, "start"),
            (4, k.food, "finish"),
            (5, k.drink, "start"),
            (6, k.drink, "finish"),
        ]:
            self.assertEqual(
                (await k.work(version, item, action)).status_code,
                200,
            )

        self.assertEqual(
            (await k.post("complete", 7, "out")).status_code,
            200,
        )

        k.key = await k.f.draft()

        k.path = f"kitchen/{k.key}/"

        item = (await k.f.send(k.key)).json()["items"][0]["id"]

        await k.work(2, item, "start")

        await k.work(3, item, "finish")

        self.assertEqual(
            (await k.post("complete", 4, "out")).status_code,
            200,
        )

        k.key = await k.f.draft()

        k.path = f"kitchen/{k.key}/"

        item = (await k.f.send(k.key)).json()["items"][0]["id"]

        await k.f.send(
            k.key,
            "items",
            "add",
            version=2,
            dish_id=2,
            quantity=1,
        )

        await k.f.send(
            k.key,
            "cancel",
            "part",
            version=3,
            item_id=item,
            reason="removed",
        )

        drink = (await k.c.get(f"orders/{k.key}")).json()["items"][0]["id"]

        self.assertEqual(
            (await k.work(4, drink, "start")).status_code,
            200,
        )

        self.assertEqual(
            (await k.post("abort", 5, "stop", reason="left")).status_code,
            200,
        )

        third = await k.f.draft()

        await k.f.send(
            third,
            "cancel",
            "cancel",
            reason="=test",
        )

        await k.f.draft()

        self.assertEqual(
            (await k.c.post("shifts/1/close")).status_code,
            200,
        )

        async with k.f.db.uow() as db:
            await db.execute(
                update(Dish).values(price=999)
            )

        for kind in SQL:
            r = await self.get(
                kind,
                shift_id="1",
            )

            self.assertEqual(
                r.status_code,
                200,
                r.text,
            )

            self.assertTrue(
                r.json(),
                kind,
            )

        totals = [
            {
                "completed": 2,
                "revenue": "350.00",
                "average_check": "175.00",
            }
        ]

        self.assertEqual(
            (await self.get("summary")).json(),
            totals,
        )

        self.assertEqual(
            (await self.get("summary", shift_id="2")).json()[0]["completed"],
            0,
        )

        self.assertEqual(
            (await self.get("waiters")).json()[0]["revenue"],
            "350.00",
        )

        self.assertEqual(
            (await self.get("dishes")).json()[0]["portions"],
            3,
        )

        self.assertEqual(
            (await self.get("categories")).json()[0]["portions"],
            4,
        )

        self.assertEqual(
            [
                i["used"]
                for i in (await self.get("ingredients")).json()
            ],
            ["7.000", "3.000"],
        )

        report = await self.get(
            "cancellations",
            format="csv",
        )

        rows = list(
            csv.DictReader(
                StringIO(report.content.decode("utf-8-sig")),
                delimiter=";",
            )
        )

        self.assertEqual(
            {i["reason"] for i in rows},
            {
                "'=test",
                "shift_closed",
                "removed",
                "left",
            },
        )

        midnight = datetime.fromisoformat(
            self.params["date_from"]
        ).replace(tzinfo=MSK)

        async with k.f.db.uow() as db:
            for key, stamp in [
                (1, midnight),
                (2, midnight + timedelta(days=1)),
            ]:
                await db.execute(
                    update(OrderEvent)
                    .where(
                        OrderEvent.action == "complete",
                        OrderEvent.order_id == key,
                    )
                    .values(created_at=stamp)
                )

        self.assertEqual(
            (await self.get("summary")).json()[0]["revenue"],
            "250.00",
        )

    @unittest.skipUnless(
        os.getenv("RUN_DB_TESTS") == "1",
        "Requires Docker",
    )
    async def test_postgres(self) -> None:
        pg = self.enterContext(
            PostgresContainer(
                "postgres:17-alpine",
                driver="asyncpg",
            )
        )

        await self.scenario(
            pg.get_connection_url()
        )