import asyncio
import logging
import os
from datetime import datetime
from hashlib import sha256
from time import time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.employees import Current
from app.auth import actor
from app.db import Resources
from app.models import Audit
from app.stock import require

router = APIRouter(tags=["Security"])

log = logging.getLogger(__name__)

MAX_BODY = 256 * 1024

RPM = max(
    1,
    int(os.getenv("CAFE_RPM", "600")),
)


class Entry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: str
    actor: str | None
    method: str
    route: str
    status: int
    created_at: datetime


@router.get("/api/audit")
async def audit(
    request: Request,
    user: Current,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    before_id: Annotated[int | None, Query(gt=0)] = None,
    status: Annotated[int | None, Query(ge=100, le=4999)] = None,
) -> list[Entry]:
    require(
        user,
        "admin",
        "security",
    )

    query = (
        select(Audit)
        .order_by(Audit.id.desc())
        .limit(limit)
    )

    if status is not None:
        query = query.where(
            Audit.status == status
        )

    if before_id is not None:
        query = query.where(
            Audit.id < before_id
        )

    db: Resources = request.app.state.resources

    async with db.uow() as session:
        return [
            Entry.model_validate(row)
            for row in await session.scalars(query)
        ]


async def read_body(
    scope: Scope,
    receive: Receive,
) -> bytes | None:
    size = Headers(scope=scope).get("content-length")

    if size and (
        len(size) > 12
        or not size.isascii()
        or not size.isdecimal()
        or int(size) > MAX_BODY
    ):
        return None

    body = bytearray()

    while True:
        part = await receive()

        if part["type"] == "http.disconnect":
            raise ConnectionError

        chunk = part.get("body", b"")

        if len(body) + len(chunk) > MAX_BODY:
            return None

        body.extend(chunk)

        if not part.get("more_body"):
            return bytes(body)


class Security:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

        self.minute = -1

        self.counts: dict[str, int] = {}

    async def allowed(
        self,
        db: Resources | None,
        ip: str,
        minute: int,
    ) -> bool:
        redis = getattr(db, "redis", None)

        if isinstance(redis, Redis):
            key = (
                f"smart-cafe:rpm:{minute}:"
                f"{sha256(ip.encode()).hexdigest()}"
            )

            try:
                async with asyncio.timeout(0.25):
                    async with redis.pipeline(transaction=True) as pipe:
                        pipe.incr(key)

                        pipe.expire(key, 65)

                        counts = await pipe.execute()

                        return int(counts[0]) <= RPM

            except (RedisError, TimeoutError):
                pass

        if self.minute != minute:
            self.counts.clear()

            self.minute = minute

        if len(self.counts) >= 4096 and ip not in self.counts:
            return False

        self.counts[ip] = self.counts.get(ip, 0) + 1

        return self.counts[ip] <= RPM

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] not in {"http", "websocket"}:
            return await self.app(
                scope,
                receive,
                send,
            )

        ws = scope["type"] == "websocket"

        api = scope["path"].startswith("/api/")

        db = getattr(
            scope["app"].state,
            "resources",
            None,
        )

        rid = uuid4().hex

        status = 500

        started = False

        async def output(message: Message) -> None:
            nonlocal status, started

            if message["type"] == "http.response.start":
                started = True

                status = message["status"]

                headers = MutableHeaders(scope=message)

                headers["X-Request-ID"] = rid

                headers["X-Content-Type-Options"] = "nosniff"

                headers["X-Frame-Options"] = "DENY"

                headers["Referrer-Policy"] = "no-referrer"

                if api:
                    headers["Cache-Control"] = "no-store"

                    headers["Content-Security-Policy"] = (
                        "default-src 'none'; frame-ancestors 'none'"
                    )

            elif message["type"] == "websocket.accept":
                started = True

                status = 101

            elif message["type"] == "websocket.close":
                status = message.get("code", 1000)

            await send(message)

        async def reject(
            code: int,
            reason: str,
            retry: int = 0,
        ) -> None:
            headers = {
                "Retry-After": str(retry)
            } if retry else {}

            await JSONResponse(
                {"error": reason},
                code,
                headers,
            )(
                scope,
                receive,
                output,
            )

        reset = actor.set(None)

        try:
            if not api:
                return await self.app(
                    scope,
                    receive,
                    output,
                )

            ip = (
                scope.get("client")
                or ("unknown", 0)
            )[0]

            now = int(time())

            if not await self.allowed(
                db,
                ip,
                now // 60,
            ):
                if ws:
                    status = 429

                    return await send(
                        {
                            "type": "websocket.close",
                            "code": 1008,
                        }
                    )

                return await reject(
                    429,
                    "Too many requests",
                    60 - now % 60,
                )

            if ws:
                return await self.app(
                    scope,
                    receive,
                    output,
                )

            try:
                body = await asyncio.wait_for(
                    read_body(scope, receive),
                    10,
                )

            except TimeoutError:
                return await reject(
                    408,
                    "Request timeout",
                )

            except ConnectionError:
                status = 499

                return

            if body is None:
                return await reject(
                    413,
                    "Request too large",
                )

            sent = False

            async def replay() -> Message:
                nonlocal sent

                if sent:
                    return await receive()

                sent = True

                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }

            await self.app(
                scope,
                replay,
                output,
            )

        except Exception:
            status = 500

            log.exception(
                "Request failed %s",
                rid,
            )

            if started or ws:
                raise

            await reject(
                500,
                "Internal server error",
            )

        finally:
            subject = actor.get()

            actor.reset(reset)

            if api and db is not None and status != 429:
                route = getattr(
                    scope.get("route"),
                    "path",
                    "unknown",
                )

                try:
                    async with db.uow() as session:
                        session.add(
                            Audit(
                                request_id=rid,
                                actor=subject,
                                route=route,
                                method="WS" if ws else scope["method"],
                                status=status,
                            )
                        )

                except Exception:
                    log.exception(
                        "Audit write failed %s",
                        rid,
                    )