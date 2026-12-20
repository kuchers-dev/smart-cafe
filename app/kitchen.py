from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import DateTime, ForeignKey, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, selectinload

from app.api.employees import Current
from app.db import Base, Resources
from app.menu.models import DishTag, Tag
from app.menu.schemas import Id
from app.orders import Order, OrderItem, Shift
from app.reservations import Confirm, Key, OrderEvent, Reservation, reserve
from app.stock import Inventory, Movement, require

router = APIRouter(prefix="/api/kitchen", tags=["Kitchen"])
Result = dict[str, Any]


class Preparation(Base):
    __tablename__ = "preparations"

    item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id"), primary_key=True)
    station: Mapped[str]

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Work(Confirm):
    action: Literal["start", "finish"]
    item_id: Id


class Abort(Confirm):
    reason: str = Field(min_length=1, max_length=250)


async def transaction(request: Request, user: Current) -> AsyncIterator[AsyncSession]:
    require(user, "cook", "barista", "manager", "waiter")

    resources: Resources = request.app.state.resources

    async with resources.uow() as session:
        yield session


Session = Annotated[AsyncSession, Depends(transaction)]

BAR = select(DishTag.dish_id).join(Tag).where(Tag.name == "bar", Tag.archived.is_(False))


@router.get("/queue")
async def queue(user: Current, db: Session) -> list[Result]:
    require(user, "cook", "barista", "manager")

    query = (
        select(Order, OrderItem, Preparation, OrderItem.dish_id.in_(BAR))
        .select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .outerjoin(Preparation, Preparation.item_id == OrderItem.id)
        .where(Order.status.in_(["confirmed", "cooking"]), Preparation.ready_at.is_(None))
        .order_by(Order.id, OrderItem.id)
    )

    rows = []

    for order, item, job, bar in await db.execute(query):
        station = job.station if job else "barista" if bar else "cook"

        if not user.cafe_roles.isdisjoint({station, "manager"}):
            rows.append(
                dict(
                    order_id=order.id,
                    version=order.version,
                    item_id=item.id,
                    name=item.name,
                    quantity=item.quantity,
                    comment=item.comment,
                    order_comment=order.comment,
                    station=station,
                    state="cooking" if job else "waiting",
                )
            )

    return rows


@router.get("/notifications")
async def notifications(user: Current, db: Session) -> list[Result]:
    require(user, "waiter", "manager")

    query = select(Order).join(Shift).where(Order.status == "ready").order_by(Order.id)

    if "manager" not in user.cafe_roles:
        query = query.where(Shift.employee_id == user.sub)

    return [
        dict(order_id=o.id, table_number=o.table_number, version=o.version)
        for o in await db.scalars(query)
    ]


async def consume(db: Session, item: OrderItem, actor: str) -> dict[str, str]:
    needs = {
        int(str(p["ingredient_id"])): Decimal(str(p["amount"])) * item.quantity for p in item.recipe
    }

    if not needs or len(needs) != len(item.recipe):
        raise HTTPException(409, "Invalid recipe")

    changes = {}

    for key, qty in sorted(needs.items()):
        row = await db.get(Inventory, key, with_for_update=True)

        hold = await db.get(Reservation, (item.order_id, key))

        if not row or not hold or qty <= 0 or hold.amount < qty or row.reserved < qty:
            raise HTTPException(409, "Reservation mismatch")

        hold.amount -= qty
        row.reserved -= qty
        row.total -= qty

        changes[str(key)] = str(-qty)

        db.add(
            Movement(
                actor=actor,
                kind="consumption",
                ingredient_id=key,
                dish_id=item.dish_id,
                delta=-qty,
                balance=row.total,
                reason=f"order={item.order_id} item={item.id}",
            )
        )

    return changes


async def execute(key: int, data: Confirm, token: str, user: Current, db: Session) -> Result:
    if isinstance(data, Work):
        require(user, "cook", "barista", "manager")
        action: str = data.action

    elif isinstance(data, Abort):
        require(user, "manager")
        action = "abort"

    else:
        require(user, "waiter", "manager")
        action = "complete"

    query = select(Shift).join(Order).where(Order.id == key)

    if action == "complete" and "manager" not in user.cafe_roles:
        query = query.where(Shift.employee_id == user.sub)

    shift = await db.scalar(query.with_for_update(read=True, of=Shift))

    if not shift:
        raise HTTPException(404, "Order not found")

    order = await db.scalar(
        select(Order).where(Order.id == key).options(selectinload(Order.items)).with_for_update()
    )

    assert order

    payload = data.model_dump(mode="json")

    prior = await db.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == key,
            OrderEvent.actor == user.sub,
            OrderEvent.request_key == token,
        )
    )

    if prior:
        if prior.action != action or prior.payload != payload:
            raise HTTPException(409, "Idempotency key reused")

        if isinstance(data, Work):
            require(user, prior.response["station"], "manager")

        return prior.response

    if shift.closed_at or order.version != data.version:
        raise HTTPException(409, "Closed shift or stale version")

    jobs = await db.scalars(select(Preparation).join(OrderItem).where(OrderItem.order_id == key))

    started = {j.item_id: j for j in jobs}

    result: Result = {"order_id": key, "action": action}

    changes: dict[str, str] = {}

    if isinstance(data, Work):
        item = next((i for i in order.items if i.id == data.item_id), None)

        if not item:
            raise HTTPException(404, "Order item not found")

        job = started.get(item.id)

        bar = await db.scalar(BAR.where(DishTag.dish_id == item.dish_id))

        station = job.station if job else "barista" if bar else "cook"

        require(user, station, "manager")

        result.update(item_id=item.id, station=station)

        if action == "start":
            if job or order.status not in {"confirmed", "cooking"}:
                raise HTTPException(409, "Cannot start")

            changes = await consume(db, item, user.sub)

            db.add(Preparation(item_id=item.id, station=station))

            if order.status == "confirmed":
                order.transition("cooking")

            else:
                order.version += 1

        else:
            if not job or job.ready_at or order.status != "cooking":
                raise HTTPException(409, "Cannot finish")

            job.ready_at = datetime.now(UTC)

            if len(started) == len(order.items) and all(j.ready_at for j in started.values()):
                order.transition("ready")

            else:
                order.version += 1

    elif isinstance(data, Abort):
        if order.status != "cooking":
            raise HTTPException(409, "Cooking order required")

        pending = [i for i in order.items if i.id not in started]

        changes = await reserve(db, order, pending, True)

        order.cancel_reason = data.reason

        order.transition("cancelled")

    else:
        order.transition("completed")

    result.update(status=order.status, version=order.version)

    db.add(
        OrderEvent(
            order_id=key,
            actor=user.sub,
            request_key=token,
            action=action,
            payload=payload,
            changes=changes,
            response=result,
        )
    )

    await db.flush()

    return result


@router.post("/{key}/work")
async def work(key: Id, data: Work, token: Key, user: Current, db: Session) -> Result:
    return await execute(key, data, token, user, db)


@router.post("/{key}/abort")
async def abort(key: Id, data: Abort, token: Key, user: Current, db: Session) -> Result:
    return await execute(key, data, token, user, db)


@router.post("/{key}/complete")
async def complete(key: Id, data: Confirm, token: Key, user: Current, db: Session) -> Result:
    return await execute(key, data, token, user, db)
