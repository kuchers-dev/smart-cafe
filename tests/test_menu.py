import unittest

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from app.auth import ROLES, Identity, identity
from app.db import Base, Resources
from app.main import create_app


class MenuTests(unittest.IsolatedAsyncioTestCase):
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

        app.state.resources = db

        self.user = Identity(
            sub="test",
            preferred_username="test",
            cafe_roles={"admin"},
        )

        app.dependency_overrides[identity] = lambda: self.user

        self.c = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test/api/menu/",
        )

        self.addAsyncCleanup(
            self.c.aclose,
        )

    async def test_access(self) -> None:
        for role in ROLES:
            self.user.cafe_roles = {role}

            response = await self.c.get(
                "dishes",
            )

            self.assertEqual(
                response.status_code,
                200,
            )

            response = await self.c.post(
                "categories",
                json={
                    "name": role,
                },
            )

            self.assertEqual(
                response.status_code,
                201 if role == "admin" else 403,
            )

    async def test_menu(self) -> None:
        c = self.c

        for path, data in [
            (
                "categories",
                {"name": "Coffee"},
            ),
            (
                "tags",
                {"name": "Hot"},
            ),
            (
                "ingredients",
                {"name": "Milk", "unit": "ml"},
            ),
            (
                "ingredients",
                {"name": "Egg", "unit": "pcs"},
            ),
        ]:
            response = await c.post(
                path,
                json=data,
            )

            self.assertEqual(
                response.status_code,
                201,
            )

        part = {
            "ingredient_id": 1,
            "amount": "120",
        }

        dish = dict(
            name="Latte",
            price="220.50",
            minutes=5,
            category_id=1,
            recipe=[part],
            tag_ids=[1],
        )

        response = await c.post(
            "dishes",
            json=dish,
        )

        self.assertEqual(
            response.status_code,
            201,
            response.text,
        )

        self.assertEqual(
            response.json()["price"],
            "220.50",
        )

        response = await c.post(
            "dishes",
            json=dish,
        )

        self.assertEqual(
            response.status_code,
            409,
        )

        response = await c.delete(
            "ingredients/1",
        )

        self.assertEqual(
            response.status_code,
            409,
        )

        for recipe in (
            [],
            [part, part],
            [{"ingredient_id": 2, "amount": "0.5"}],
        ):
            response = await c.put(
                "dishes/1",
                json={
                    **dish,
                    "recipe": recipe,
                },
            )

            self.assertEqual(
                response.status_code,
                422,
            )

        response = await c.put(
            "dishes/1",
            json={
                **dish,
                "category_id": 99,
            },
        )

        self.assertEqual(
            response.status_code,
            404,
        )

        response = await c.get(
            "dishes?q=lat&tag_id=1&sort=price&limit=1",
        )

        self.assertEqual(
            response.json()[0]["recipe"][0]["amount"],
            "120.000",
        )

        response = await c.put(
            "dishes/1",
            json={
                **dish,
                "recipe": [
                    {
                        **part,
                        "amount": "100",
                    },
                ],
            },
        )

        self.assertEqual(
            response.json()["recipe"][0]["amount"],
            "100.000",
        )

        response = await c.delete(
            "dishes/1",
        )

        self.assertEqual(
            response.status_code,
            204,
        )

        response = await c.get(
            "dishes",
        )

        self.assertEqual(
            response.json(),
            [],
        )

        response = await c.get(
            "dishes?archived=true",
        )

        self.assertEqual(
            len(response.json()),
            1,
        )

        response = await c.delete(
            "ingredients/1",
        )

        self.assertEqual(
            response.status_code,
            204,
        )
