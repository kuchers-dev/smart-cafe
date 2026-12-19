import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, WebSocket
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import Identity, identity
from app.db import Base, Resources
from app.live import Epoch, Job, deliver, live
from app.main import create_app
from app.models import Employee


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.app = create_app()

        self.user = Identity(
            sub="u",
            preferred_username="user",
            cafe_roles={"admin"},
        )

        self.app.dependency_overrides[identity] = lambda: self.user

        self.db = Resources.__new__(Resources)

        self.app.state.resources = self.db

        engine = create_async_engine("sqlite+aiosqlite://")

        self.addAsyncCleanup(engine.dispose)

        self.db.sessions = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with self.db.uow() as session:
            session.add(
                Epoch(
                    id=1,
                    value="initial",
                )
            )

            session.add(
                Employee(
                    subject="u",
                    username="user",
                    blocked=False,
                )
            )

        self.redis = AsyncMock()

        self.db.redis = self.redis

        self.redis.get.return_value = None

        self.redis.set.return_value = True

    async def test_cache(self) -> None:
        data: dict[str, bytes] = {}

        self.redis.get.side_effect = data.get

        self.redis.set.side_effect = lambda k, v, **kw: data.setdefault(k, v)

        async with AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test/api/menu/",
        ) as c:
            self.assertEqual(
                (await c.get("tags")).json(),
                [],
            )

            self.assertEqual(
                (await c.get("tags")).json(),
                [],
            )

            self.assertEqual(
                self.redis.set.await_count,
                2,
            )

            self.assertEqual(
                (await c.post("tags", json={"name": "bar"})).status_code,
                201,
            )

            self.assertEqual(
                (await c.get("tags")).json()[0]["name"],
                "bar",
            )

            self.user.cafe_roles = {"security"}

            self.assertEqual(
                (await c.get("dishes?q=tea")).status_code,
                403,
            )

            self.redis.get.side_effect = RedisError()

            self.assertEqual(
                (await c.get("tags")).json()[0]["name"],
                "bar",
            )

    async def test_retry(self) -> None:
        past = datetime(2020, 1, 1, tzinfo=UTC)

        async with self.db.uow() as session:
            session.add(
                Job(
                    event_id=1,
                    due=past,
                )
            )

        self.redis.set.side_effect = RedisError()

        self.assertFalse(
            await deliver(self.db)
        )

        async with self.db.uow() as session:
            job = await session.get(Job, 1)

            assert job

            self.assertEqual(job.attempts, 1)

            job.due = past

        self.redis.set.side_effect = None

        self.assertTrue(
            await deliver(self.db)
        )

        self.assertFalse(
            await deliver(self.db)
        )

    async def test_socket(self) -> None:
        async def connect() -> list[dict[str, object]]:
            receive = AsyncMock(
                side_effect=[
                    {
                        "type": "websocket.connect",
                    },
                    {
                        "type": "websocket.receive",
                        "text": "token",
                    },
                    {
                        "type": "websocket.disconnect",
                        "code": 1000,
                    },
                ]
            )

            send = AsyncMock()

            ws = WebSocket(
                {
                    "type": "websocket",
                    "app": self.app,
                },
                receive,
                send,
            )

            await live(ws)

            return [
                call.args[0]
                for call in send.await_args_list
            ]

        with patch(
            "app.live.identity",
            return_value=self.user,
        ) as auth:
            self.assertEqual(
                (await connect())[-1]["code"],
                4403,
            )

            self.user.cafe_roles = {"waiter"}

            self.assertEqual(
                (await connect())[-1]["text"],
                "[]",
            )

            async with self.db.uow() as session:
                employee = await session.get(Employee, "u")

                assert employee

                employee.blocked = True

            self.assertEqual(
                (await connect())[-1]["code"],
                4403,
            )

            auth.side_effect = HTTPException(401)

            self.assertEqual(
                (await connect())[-1]["code"],
                4401,
            )