import os
import unittest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import update
from testcontainers.community.postgres import PostgresContainer

from app.insights import DAY, estimate
from app.reports import MSK
from app.reservations import OrderEvent
from app.stock import Stop
from tests import test_kitchen


class Insights(unittest.IsolatedAsyncioTestCase):
    async def setup_cafe(self, url: str = "sqlite+aiosqlite://") -> None:
        self.k = test_kitchen.Kitchen()
        self.k.url = url
        self.k.addAsyncCleanup = self.addAsyncCleanup  # type: ignore[method-assign]
        await self.k.asyncSetUp()
        self.c = self.k.c

    def test_weekday(self) -> None:
        self.assertEqual(estimate([], 1), [])
        self.assertEqual(estimate([1, 2], 1), [2])
        self.assertEqual(estimate([1, 2, 3, 4, 5, 6, 7] * 4, 7), [2, 3, 4, 5, 6, 7, 1])

    async def test_invoice(self) -> None:
        await self.setup_cafe()
        headers = {"Content-Type": "application/octet-stream"}
        path = "insights/invoice"
        for url in ("forecast", "anomalies"):
            self.assertEqual((await self.c.get("insights/" + url)).status_code, 403)
        self.assertEqual((await self.c.post(path, headers=headers, content=b"x")).status_code, 403)
        self.k.user.cafe_roles = {"manager"}
        self.assertEqual((await self.c.post(path, headers=headers, content=b"x")).status_code, 422)
        before = (await self.c.get("stock")).json()
        with patch("app.insights.recognize", return_value="1 1,5 кг\n2 5 ml\nUnknown 2 g"):
            result = (await self.c.post(path, headers=headers, content=b"x")).json()
        self.assertEqual(result[0]["delivery"]["amount"], "1500.0")
        self.assertIsNone(result[1]["delivery"])
        self.assertIsNone(result[2]["delivery"])
        self.assertEqual((await self.c.get("stock")).json(), before)
        r = await self.c.post("stock/movements", json=result[0]["delivery"])
        self.assertEqual(r.status_code, 201, r.text)

    @unittest.skipUnless(os.getenv("RUN_DB_TESTS") == "1", "Requires PostgreSQL")
    async def test_postgres(self) -> None:
        pg = self.enterContext(PostgresContainer("postgres:17-alpine", driver="asyncpg"))
        await self.setup_cafe(pg.get_connection_url())
        k = self.k
        await k.setup_order()
        k.user.cafe_roles = {"manager"}
        self.assertEqual((await self.c.get("insights/forecast")).json()["orders"], [])
        for v, item, action in [
            (3, k.food, "start"),
            (4, k.food, "finish"),
            (5, k.drink, "start"),
            (6, k.drink, "finish"),
        ]:
            self.assertEqual((await k.work(v, item, action)).status_code, 200)
        self.assertEqual((await k.post("complete", 7, "out")).status_code, 200)
        async with k.f.db.uow() as db:
            await db.execute(
                update(OrderEvent)
                .where(OrderEvent.action == "complete")
                .values(created_at=datetime.now(MSK) - DAY)
            )
        result = (await self.c.get("insights/suggest/1")).json()
        self.assertEqual(result["upsell"][0]["pairs"], 1)
        self.assertEqual(result["alternatives"][0]["dish_id"], 2)
        async with k.f.db.uow() as db:
            db.add(Stop(dish_id=2, reason="test"))
        self.assertEqual((await self.c.get("insights/suggest/1")).json()["upsell"], [])
        plan = (await self.c.get("insights/forecast?days=7")).json()
        self.assertEqual(plan["orders"], [1] * 7)
        self.assertEqual(plan["purchases"][0]["buy"], "22.000")
        for _ in range(3):
            await k.f.send(await k.f.draft(), "cancel", reason="test")
        flags = (await self.c.get("insights/anomalies")).json()
        self.assertEqual(flags[0]["operations"], 3)
