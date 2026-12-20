from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import Field
from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, selectinload

from app.api.employees import Current
from app.api.orders import DB
from app.db import Base
from app.menu.models import Dish, Ingredient
from app.menu.schemas import Id, Input
from app.orders import Draft, Line, Order, OrderItem, OrderView, Shift, save
from app.stock import ZERO, Inventory, Stop

router = APIRouter(prefix="/api/orders", tags=["Reservations"])
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9._:-]{1,100}$")]


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (CheckConstraint("amount >= 0 AND released >= 0"),)

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)

    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("inventory.ingredient_id"), primary_key=True
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    released: Mapped[Decimal] = mapped_column(Numeric(18, 3))


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (UniqueConstraint("order_id", "actor", "request_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    actor: Mapped[str]
    request_key: Mapped[str]
    action: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    changes: Mapped[dict[str, str]] = mapped_column(JSON)
    response: Mapped[dict[str, Any]] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Confirm(Input):
    version: Id


class Cancel(Confirm):
    item_id: Id | None = None
    reason: str = Field(min_length=1, max_length=250)


class Add(Confirm):
    dish_id: Id
    quantity: int = Field(ge=1, le=999, strict=True)
    comment: str = Field(default="", max_length=500)


async def reserve(db: DB, order: Order, lines: list[OrderItem], release: bool) -> dict[str, str]:
    if not release:
        ids = sorted({i.dish_id for i in lines})

        dishes = await db.scalars(
            select(Dish).where(Dish.id.in_(ids)).order_by(Dish.id).with_for_update(read=True)
        )

        for dish in dishes:
            if dish.archived or await db.get(Stop, dish.id) is not None:
                raise HTTPException(409, {"stopped": dish.name})

    need: dict[int, Decimal] = defaultdict(Decimal)
    names: dict[int, list[str]] = defaultdict(list)

    for line in lines:
        if not line.recipe:
            raise HTTPException(409, "Empty recipe")

        for part in line.recipe:
            key = int(str(part["ingredient_id"]))
            need[key] += Decimal(str(part["amount"])) * line.quantity
            names[key].append(line.name)

    ingredients = await db.scalars(
        select(Ingredient)
        .where(Ingredient.id.in_(need.keys()))
        .order_by(Ingredient.id)
        .with_for_update(read=True)
    )

    catalog = {i.id: i for i in ingredients}

    rows = await db.scalars(
        select(Inventory)
        .where(Inventory.ingredient_id.in_(need.keys()))
        .order_by(Inventory.ingredient_id)
        .with_for_update()
    )

    stock = {r.ingredient_id: r for r in rows}

    missing = []

    for key, qty in need.items():
        row = stock.get(key)
        item = catalog.get(key)

        free = row.total - row.reserved if row and item and not item.archived else ZERO

        if not release and free < qty:
            missing.append(
                dict(
                    dish=names[key],
                    ingredient=item.name if item else str(key),
                    need=str(qty),
                    available=str(free),
                )
            )

    if missing:
        raise HTTPException(409, {"shortages": missing})

    changes = {}

    for key, qty in need.items():
        balance = stock[key]
        hold = await db.get(Reservation, (order.id, key))

        if release:
            if not hold or hold.amount < qty or balance.reserved < qty:
                raise HTTPException(409, "Reservation mismatch")

            hold.released += qty

        elif hold is None:
            hold = Reservation(order_id=order.id, ingredient_id=key, amount=ZERO, released=ZERO)
            db.add(hold)

        delta = -qty if release else qty

        hold.amount += delta
        balance.reserved += delta

        changes[str(key)] = str(delta)

    return changes


async def execute(key: int, data: Confirm, token: str, user: Current, db: DB) -> OrderView:
    action = "cancel" if isinstance(data, Cancel) else "add" if isinstance(data, Add) else "confirm"

    query = select(Shift).join(Order).where(Order.id == key)

    if "manager" not in user.cafe_roles:
        query = query.where(Shift.employee_id == user.sub)

    shift = await db.scalar(query.with_for_update(read=True, of=Shift))

    if not shift:
        raise HTTPException(404, "Order not found")

    order = await db.scalar(
        select(Order).where(Order.id == key).options(selectinload(Order.items)).with_for_update()
    )

    assert order

    payload = data.model_dump(mode="json")

    event = await db.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == key,
            OrderEvent.actor == user.sub,
            OrderEvent.request_key == token,
        )
    )

    if event:
        if event.action != action or event.payload != payload:
            raise HTTPException(409, "Idempotency key reused")

        return OrderView.model_validate(event.response)

    if shift.closed_at or order.version != data.version:
        raise HTTPException(409, "Closed shift or stale version")

    changes: dict[str, str] = {}

    if isinstance(data, Cancel):
        if order.status not in {"draft", "confirmed"}:
            raise HTTPException(409, "Cannot cancel")

        lines = [i for i in order.items if data.item_id is None or i.id == data.item_id]

        if data.item_id is not None and not lines:
            raise HTTPException(404, "Order item not found")

        if order.status == "confirmed":
            changes = await reserve(db, order, lines, True)

        if len(lines) == len(order.items):
            order.transition("cancelled")
            order.cancel_reason = data.reason

        else:
            order.items.remove(lines[0])
            order.version += 1

    elif isinstance(data, Add):
        if order.status != "confirmed" or len(order.items) >= 100:
            raise HTTPException(409, "Cannot add item")

        items = [
            Line(id=i.id, dish_id=i.dish_id, quantity=i.quantity, comment=i.comment)
            for i in order.items
        ]

        items.append(Line(dish_id=data.dish_id, quantity=data.quantity, comment=data.comment))

        draft = Draft(
            kind="hall" if order.kind == "hall" else "takeaway",
            table_number=order.table_number,
            comment=order.comment,
            items=items,
        )

        await save(db, order, draft)

        changes = await reserve(db, order, [order.items[-1]], False)

        order.version += 1

    else:
        if order.status != "draft" or not order.items:
            raise HTTPException(409, "Nonempty draft required")

        changes = await reserve(db, order, order.items, False)

        order.transition("confirmed")

    await db.flush()

    result = OrderView.model_validate(order)

    db.add(
        OrderEvent(
            order_id=key,
            actor=user.sub,
            request_key=token,
            action=action,
            payload=payload,
            changes=changes,
            response=result.model_dump(mode="json"),
        )
    )

    await db.flush()

    return result


@router.post("/{key}/confirm")
async def confirm(key: Id, data: Confirm, token: Key, user: Current, db: DB) -> OrderView:
    return await execute(key, data, token, user, db)


@router.post("/{key}/cancel")
async def cancel(key: Id, data: Cancel, token: Key, user: Current, db: DB) -> OrderView:
    return await execute(key, data, token, user, db)


@router.post("/{key}/items")
async def add(key: Id, data: Add, token: Key, user: Current, db: DB) -> OrderView:
    return await execute(key, data, token, user, db)
