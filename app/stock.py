from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.auth import Identity
from app.db import Base
from app.menu.models import Dish, Ingredient, Recipe
from app.menu.repository import MenuRepository
from app.menu.schemas import Id, Input

ZERO = Decimal("0.000")
MAX = Decimal("999999999.999")


class Inventory(Base):
    __tablename__ = "inventory"

    __table_args__ = (
        CheckConstraint(
            "total >= reserved AND reserved >= 0",
        ),
    )

    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("ingredients.id"),
        primary_key=True,
    )

    total: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        default=ZERO,
    )

    reserved: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        default=ZERO,
    )


class Stop(Base):
    __tablename__ = "manual_stops"

    dish_id: Mapped[int] = mapped_column(
        ForeignKey("dishes.id"),
        primary_key=True,
    )

    reason: Mapped[str]


class Movement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    actor: Mapped[str]

    kind: Mapped[str]

    ingredient_id: Mapped[int | None] = mapped_column(
        ForeignKey("ingredients.id"),
    )

    dish_id: Mapped[int | None] = mapped_column(
        ForeignKey("dishes.id"),
    )

    delta: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3),
    )

    balance: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3),
    )

    reason: Mapped[str]

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Operation(Input):
    kind: Literal[
        "delivery",
        "write_off",
        "adjustment",
    ]

    ingredient_id: Id

    amount: Decimal = Field(
        max_digits=12,
        decimal_places=3,
    )

    reason: str = Field(
        min_length=1,
        max_length=250,
    )


class Manual(Input):
    stopped: StrictBool

    reason: str = Field(
        min_length=1,
        max_length=250,
    )


class Event(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    actor: str
    kind: str
    ingredient_id: int | None
    dish_id: int | None
    delta: Decimal | None
    balance: Decimal | None
    reason: str
    created_at: datetime


class Stock(BaseModel):
    ingredient_id: int
    name: str
    unit: str
    total: Decimal
    reserved: Decimal
    free: Decimal


class Availability(BaseModel):
    dish_id: int
    name: str
    portions: int
    stopped: bool
    manual_reason: str | None
    missing: list[str]


def require(
    user: Identity,
    *roles: str,
) -> None:
    if user.cafe_roles.isdisjoint(roles):
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )


def stock(
    item: Ingredient,
    row: Inventory | None,
) -> Stock:
    total, reserved = (
        (row.total, row.reserved)
        if row
        else (ZERO, ZERO)
    )

    return Stock(
        ingredient_id=item.id,
        name=item.name,
        unit=item.unit,
        total=total,
        reserved=reserved,
        free=total - reserved,
    )


async def change(
    db: AsyncSession,
    user: Identity,
    op: Operation,
) -> Stock:
    if op.kind == "write_off":
        require(
            user,
            "manager",
            "cook",
            "barista",
        )

    else:
        require(
            user,
            "manager",
        )

    item = await MenuRepository(db).get(
        Ingredient,
        op.ingredient_id,
    )

    if op.amount == 0 or (
        op.kind != "adjustment"
        and op.amount < 0
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid amount",
        )

    if item.unit == "pcs" and op.amount % 1:
        raise HTTPException(
            status_code=422,
            detail="Whole pieces required",
        )

    row = await db.get(
        Inventory,
        item.id,
        with_for_update=True,
    )

    if row is None:
        row = Inventory(
            ingredient_id=item.id,
            total=ZERO,
            reserved=ZERO,
        )

        db.add(row)

    delta = (
        -op.amount
        if op.kind == "write_off"
        else op.amount
    )

    if row.total + delta < row.reserved:
        raise HTTPException(
            status_code=409,
            detail="Insufficient free stock",
        )

    if row.total + delta > MAX:
        raise HTTPException(
            status_code=409,
            detail="Stock capacity exceeded",
        )

    row.total += delta

    db.add(
        Movement(
            actor=user.sub,
            kind=op.kind,
            ingredient_id=item.id,
            delta=delta,
            balance=row.total,
            reason=op.reason,
        ),
    )

    await db.flush()

    return stock(
        item,
        row,
    )


async def availability(
    db: AsyncSession,
    only_stopped: bool,
) -> list[Availability]:
    query = (
        select(
            Dish,
            Stop.reason,
            Recipe,
            Ingredient,
            Inventory,
        )
        .outerjoin(
            Stop,
            Stop.dish_id == Dish.id,
        )
        .outerjoin(
            Recipe,
            Recipe.dish_id == Dish.id,
        )
        .outerjoin(
            Ingredient,
            Ingredient.id == Recipe.ingredient_id,
        )
        .outerjoin(
            Inventory,
            Inventory.ingredient_id == Ingredient.id,
        )
        .where(
            Dish.archived.is_(False),
        )
        .order_by(
            Dish.id,
            Ingredient.id,
        )
    )

    result: dict[int, Availability] = {}

    for dish, reason, part, item, row in await db.execute(query):
        count = 0

        if part and item and not item.archived and row:
            count = int(
                (row.total - row.reserved) // part.amount,
            )

        card = result.setdefault(
            dish.id,
            Availability(
                dish_id=dish.id,
                name=dish.name,
                portions=count,
                stopped=reason is not None,
                manual_reason=reason,
                missing=[],
            ),
        )

        card.portions = min(
            card.portions,
            count,
        )

        if count == 0:
            card.missing.append(
                item.name if item else "No recipe",
            )

            card.stopped = True

    return [
        card
        for card in result.values()
        if not only_stopped or card.stopped
    ]