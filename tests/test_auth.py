import logging
import time
import unittest
from collections.abc import AsyncIterator
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import ISSUER, ROLES
from app.core.logging import JsonFormatter
from app.db import Base, Resources
from app.main import create_app
from app.models import BlockEvent
from app.security import MAX_BODY


class AuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        app = create_app()

        db = Resources.__new__(Resources)

        db.engine = create_async_engine(
            "sqlite+aiosqlite://"
        )

        db.sessions = async_sessionmaker(
            db.engine,
            expire_on_commit=False,
        )

        self.db = db

        self.addAsyncCleanup(
            db.engine.dispose
        )

        async with db.engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all
            )

        app.state.resources = db

        self.client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        )

        self.addAsyncCleanup(
            self.client.aclose
        )

        self.key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        key = SimpleNamespace(
            key=self.key.public_key()
        )

        self.enterContext(
            patch(
                "app.auth.keys.get_signing_key_from_jwt",
                return_value=key,
            )
        )

    def login(
        self,
        role: str,
        **changes: object,
    ) -> None:
        now = int(time.time())

        claims = dict(
            sub=role,
            preferred_username=role,
            cafe_roles=[role],
            iss=ISSUER,
            iat=now,
            exp=now + 300,
            aud="smart-cafe-api",
            azp="smart-cafe-swagger",
            typ="Bearer",
        )

        token = jwt.encode(
            {
                **claims,
                **changes,
            },
            self.key,
            algorithm="RS256",
        )

        self.client.headers["Authorization"] = "Bearer " + token

    async def test_token(self) -> None:
        url = "/api/employees/me"

        self.assertEqual(
            (await self.client.get(url)).status_code,
            401,
        )

        for changes in (
            {"exp": 0},
            {"aud": "wrong"},
            {"iss": "wrong"},
            {"azp": "other"},
            {"typ": "ID"},
            {"iat": None},
        ):
            self.login(
                "admin",
                **changes,
            )

            self.assertEqual(
                (await self.client.get(url)).status_code,
                401,
            )

        self.login("guest")

        self.assertEqual(
            (await self.client.get(url)).status_code,
            403,
        )

    async def test_roles(self) -> None:
        url = "/api/employees"

        for role in sorted(ROLES):
            self.login(role)

            self.assertEqual(
                (await self.client.get(url)).status_code,
                200,
            )

            if role != "admin":
                r = await self.client.patch(
                    url + "/admin",
                    json={"blocked": True},
                )

                self.assertEqual(
                    r.status_code,
                    403,
                )

        self.login("waiter")

        old = self.client.headers["Authorization"]

        self.login("admin")

        for blocked in (True, False):
            r = await self.client.patch(
                url + "/waiter",
                json={"blocked": blocked},
            )

            self.assertEqual(
                r.status_code,
                200,
            )

            r = await self.client.get(
                url + "/me",
                headers={"Authorization": old},
            )

            self.assertEqual(
                r.status_code,
                403 if blocked else 200,
            )

        async with self.db.uow() as session:
            events = await session.scalars(
                select(BlockEvent.blocked)
                .order_by(BlockEvent.id)
            )

            self.assertEqual(
                list(events),
                [True, False],
            )

    async def test_audit(self) -> None:
        c = self.client

        url = "/api/employees/me"

        denial = await c.get(
            url,
            params={"q": "private-value"},
        )

        self.assertEqual(
            denial.status_code,
            401,
        )

        self.assertEqual(
            denial.headers["x-content-type-options"],
            "nosniff",
        )

        self.assertEqual(
            denial.headers["x-frame-options"],
            "DENY",
        )

        self.assertEqual(
            denial.headers["cache-control"],
            "no-store",
        )

        for role in sorted(ROLES):
            self.login(role)

            r = await c.get("/api/audit")

            self.assertEqual(
                r.status_code,
                200 if role in {"admin", "security"} else 403,
            )

        self.login("security")

        r = await c.get(
            "/api/audit",
            params={"status": 401},
        )

        entry = r.json()[0]

        self.assertEqual(
            entry["route"],
            url,
        )

        self.assertEqual(
            entry["request_id"],
            denial.headers["x-request-id"],
        )

        self.assertIsNone(
            entry["actor"]
        )

        denied = (
            await c.get("/api/audit?status=403")
        ).json()

        self.assertEqual(
            {i["actor"] for i in denied},
            ROLES - {"admin", "security"},
        )

        self.assertNotIn(
            "private-value",
            r.text,
        )

        self.assertNotIn(
            "Bearer",
            r.text,
        )

        self.assertEqual(
            (await c.get("/docs")).status_code,
            200,
        )

    async def test_ownership(self) -> None:
        self.login(
            "waiter",
            sub="one",
        )

        c = self.client

        self.assertEqual(
            (await c.post("/api/shifts")).status_code,
            201,
        )

        draft = {
            "kind": "takeaway",
            "items": [],
        }

        order = (
            await c.post(
                "/api/orders",
                json=draft,
            )
        ).json()

        url = f"/api/orders/{order['id']}"

        self.login(
            "waiter",
            sub="two",
        )

        self.assertEqual(
            (await c.get(url)).status_code,
            404,
        )

        self.assertEqual(
            (
                await c.put(
                    url,
                    json={
                        **draft,
                        "version": 1,
                    },
                )
            ).status_code,
            404,
        )

        self.login(
            "waiter",
            sub="one",
        )

        r = await c.put(
            url,
            json={
                **draft,
                "version": 1,
                "status": "completed",
            },
        )

        self.assertEqual(
            r.status_code,
            422,
        )

        self.assertEqual(
            (await c.get(url)).json()["status"],
            "draft",
        )

    async def test_sql_parameters(self) -> None:
        self.login("admin")

        c = self.client

        name = "O'Brien_100%"

        inserts: list[tuple[str, str]] = []

        @event.listens_for(
            self.db.engine.sync_engine,
            "before_cursor_execute",
        )
        def capture(*args: object) -> None:
            sql = str(args[2])

            if "INSERT INTO categories" in sql:
                inserts.append(
                    (
                        sql,
                        str(args[3]),
                    )
                )

        r = await c.post(
            "/api/menu/categories",
            json={"name": name},
        )

        self.assertEqual(
            len(inserts),
            1,
        )

        self.assertNotIn(
            name,
            inserts[0][0],
        )

        self.assertIn(
            name,
            inserts[0][1],
        )

        self.assertEqual(
            r.status_code,
            201,
        )

        self.assertEqual(
            r.json()["name"],
            name,
        )

        rows = (
            await c.get("/api/menu/categories")
        ).json()

        self.assertEqual(
            [i["name"] for i in rows],
            [name],
        )

        self.assertEqual(
            (
                await c.get(
                    "/api/menu/dishes",
                    params={"sort": name},
                )
            ).status_code,
            422,
        )

        self.assertEqual(
            (
                await c.get(
                    "/api/reports/summary",
                    params={
                        "date_from": "2026-01-01",
                        "date_to": "2026-01-01",
                        "shift_id": name,
                    },
                )
            ).status_code,
            422,
        )

    async def test_limits(self) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            yield b"a" * MAX_BODY
            yield b"b"

        c = self.client

        url = "/api/menu/tags"

        with (
            patch(
                "app.security.time",
                return_value=120,
            ),
            patch(
                "app.security.RPM",
                2,
            ),
        ):
            self.assertEqual(
                (
                    await c.post(
                        url,
                        content=b"a" * (MAX_BODY + 1),
                    )
                ).status_code,
                413,
            )

            self.assertEqual(
                (
                    await c.post(
                        url,
                        content=chunks(),
                    )
                ).status_code,
                413,
            )

            r = await c.get(url)

            self.assertEqual(
                r.status_code,
                429,
            )

            self.assertEqual(
                r.headers["retry-after"],
                "60",
            )

            self.assertEqual(
                (await c.get("/health")).status_code,
                200,
            )

        with patch(
            "app.security.time",
            return_value=180,
        ):
            self.assertEqual(
                (await c.get(url)).status_code,
                401,
            )

    def test_log(self) -> None:
        exc = ValueError("private-value")

        record = logging.LogRecord(
            "app",
            logging.ERROR,
            __file__,
            1,
            "Failed",
            (),
            (
                ValueError,
                exc,
                None,
            ),
        )

        line = JsonFormatter().format(record)

        self.assertIn(
            "ValueError",
            line,
        )

        self.assertNotIn(
            "private-value",
            line,
        )