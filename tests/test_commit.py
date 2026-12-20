import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from starlette.types import Message

from app.api.employees import active
from app.api.orders import DB


class CommitTests(unittest.IsolatedAsyncioTestCase):
    async def test_commit_before_response(self) -> None:
        events: list[str] = []

        @asynccontextmanager
        async def uow() -> AsyncIterator[object]:
            yield object()
            events.append("commit")

        app = FastAPI()
        app.state.resources = SimpleNamespace(uow=uow)
        app.dependency_overrides[active] = lambda: SimpleNamespace(cafe_roles={"waiter"})

        @app.post("/")
        async def create(db: DB) -> str:
            events.append("create")
            return "ok"

        async def receive() -> dict[str, str]:
            return {"type": "http.request"}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                events.append("response")

        scope = dict(type="http", path="/", method="POST", headers=[], query_string=b"")
        await app(scope, receive, send)
        self.assertEqual(events, ["create", "commit", "response"])
