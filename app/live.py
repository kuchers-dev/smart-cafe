import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import DateTime, ForeignKey, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.auth import identity
from app.db import Base, Resources
from app.kitchen import notifications
from app.models import Employee

router = APIRouter()

log = logging.getLogger(__name__)

TTL = int(os.getenv("CAFE_MENU_TTL", "60"))

SIGNAL = "smart-cafe:ready:v1"


class Epoch(Base):
    __tablename__ = "menu_epoch"

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[str]


class Job(Base):
    __tablename__ = "notification_jobs"

    event_id: Mapped[int] = mapped_column(
        ForeignKey("order_events.id"), primary_key=True
    )

    attempts: Mapped[int] = mapped_column(default=0, server_default="0")

    due: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


async def cached[T](
    db: AsyncSession,
    args: tuple[Any, ...],
    adapter: TypeAdapter[T],
    load: Callable[[], Awaitable[T]],
) -> T:
    redis: Redis | None = db.info.get("redis")

    if redis is None or TTL <= 0:
        return await load()

    version = await db.scalar(
        select(Epoch.value).where(Epoch.id == 1)
    )

    if not version:
        return await load()

    digest = sha256(repr(args).encode()).hexdigest()

    key = f"smart-cafe:menu:v1:{version}:{digest}"

    for _ in range(10):
        try:
            async with asyncio.timeout(0.25):
                hit = await redis.get(key)

                if hit is not None:
                    return adapter.validate_json(hit)

                if await redis.set(
                    key + ":loading",
                    "1",
                    nx=True,
                    ex=5,
                ):
                    break

        except (RedisError, TimeoutError, ValidationError):
            return await load()

        await asyncio.sleep(0.03)

    else:
        return await load()

    result = await load()

    try:
        async with asyncio.timeout(0.25):
            await redis.set(
                key,
                adapter.dump_json(result),
                ex=TTL,
            )

    except (RedisError, TimeoutError):
        pass

    return result


async def deliver(db: Resources) -> bool:
    async with db.uow() as session:
        jobs = list(
            await session.scalars(
                select(Job)
                .where(Job.due <= func.now())
                .order_by(Job.due)
                .limit(100)
                .with_for_update(skip_locked=True)
            )
        )

        if not jobs:
            return False

        try:
            async with asyncio.timeout(1):
                await db.redis.set(
                    SIGNAL,
                    uuid4().hex,
                    ex=3600,
                )

        except (RedisError, TimeoutError):
            for job in jobs:
                job.attempts += 1

                job.due = datetime.now(UTC) + timedelta(
                    seconds=min(60, 2 ** min(job.attempts, 6))
                )

            log.warning(
                "Redis unavailable, rescheduled %d notifications",
                len(jobs),
            )

            return False

        for job in jobs:
            await session.delete(job)

        return True


async def worker(db: Resources) -> None:
    while True:
        try:
            if not await deliver(db):
                await asyncio.sleep(1)

        except Exception:
            log.exception("Notification worker failed")
            await asyncio.sleep(3)


@router.websocket("/api/kitchen/live")
async def live(ws: WebSocket) -> None:
    await ws.accept()

    db: Resources = ws.app.state.resources

    previous = None
    marker = None
    ticks = 0

    try:
        token = await asyncio.wait_for(
            ws.receive_text(),
            10,
        )

        while True:
            user = await identity(token)

            if user.cafe_roles.isdisjoint({"manager", "waiter"}):
                raise HTTPException(403)

            try:
                async with asyncio.timeout(0.25):
                    current = await db.redis.get(SIGNAL)

            except (RedisError, TimeoutError):
                current = None

            async with db.uow() as session:
                employee = await session.get(Employee, user.sub)

                if employee and employee.blocked:
                    raise HTTPException(403)

                if current is None or marker != current or ticks % 5 == 0:
                    rows = await notifications(user, session)

                    marker = current

                    if rows != previous:
                        await asyncio.wait_for(
                            ws.send_json(rows),
                            3,
                        )

                        previous = rows

            ticks += 1

            try:
                message = await asyncio.wait_for(
                    ws.receive(),
                    1,
                )

            except TimeoutError:
                continue

            if message["type"] == "websocket.disconnect":
                return

            await ws.close(1008)

            return

    except WebSocketDisconnect:
        return

    except HTTPException as exc:
        await ws.close(
            4403 if exc.status_code == 403
            else 4401 if exc.status_code == 401
            else 1013
        )

    except (TimeoutError, KeyError):
        await ws.close(1008)