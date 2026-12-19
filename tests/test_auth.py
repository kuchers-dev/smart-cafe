import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from app.auth import ISSUER, ROLES
from app.db import Base, Resources
from app.main import create_app
from app.models import BlockEvent


class AuthTests(unittest.IsolatedAsyncioTestCase):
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

        self.db = db

        self.addAsyncCleanup(
            db.engine.dispose,
        )

        async with db.engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
            )

        app.state.resources = db

        self.client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        )

        self.addAsyncCleanup(
            self.client.aclose,
        )

        self.key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        key = SimpleNamespace(
            key=self.key.public_key(),
        )

        self.enterContext(
            patch(
                "app.auth.keys.get_signing_key_from_jwt",
                return_value=key,
            ),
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

        response = await self.client.get(url)

        self.assertEqual(
            response.status_code,
            401,
        )

        for changes in (
            {"exp": 0},
            {"aud": "wrong"},
            {"iss": "wrong"},
        ):
            self.login(
                "admin",
                **changes,
            )

            response = await self.client.get(url)

            self.assertEqual(
                response.status_code,
                401,
            )

        self.login("guest")

        response = await self.client.get(url)

        self.assertEqual(
            response.status_code,
            403,
        )

    async def test_roles(self) -> None:
        url = "/api/employees"

        for role in sorted(ROLES):
            self.login(role)

            response = await self.client.get(url)

            self.assertEqual(
                response.status_code,
                200,
            )

            if role != "admin":
                response = await self.client.patch(
                    url + "/admin",
                    json={
                        "blocked": True,
                    },
                )

                self.assertEqual(
                    response.status_code,
                    403,
                )

        self.login("waiter")

        old = self.client.headers["Authorization"]

        self.login("admin")

        for blocked in (True, False):
            response = await self.client.patch(
                url + "/waiter",
                json={
                    "blocked": blocked,
                },
            )

            self.assertEqual(
                response.status_code,
                200,
            )

            response = await self.client.get(
                url + "/me",
                headers={
                    "Authorization": old,
                },
            )

            self.assertEqual(
                response.status_code,
                403 if blocked else 200,
            )

        async with self.db.uow() as session:
            events = await session.scalars(
                select(BlockEvent.blocked).order_by(
                    BlockEvent.id,
                ),
            )

            self.assertEqual(
                list(events),
                [True, False],
            )