from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    func,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.menu.models import Dish
from app.menu.repository import MenuRepository
from app.menu.schemas import Id, Input

OPEN = text("closed_at IS NULL")

PLACE = (
    "(kind='hall' AND table_number IS NOT NULL AND table_number>0) OR "
    "(kind='takeaway' AND table_number IS NULL)"
)

TRANSITIONS = {
    "draft": {"confirmed", "cancelled"},
    "confirmed": {"cooking", "cancelled"},
    "cooking": {"ready", "cancelled"},
    "ready": {"completed"},
}


class Shift(Base):
    __tablename__ = "shifts"

    __table_args__ = (
        Index(
            "uq_open_shift",
            "employee_id",
            unique=True,
            postgresql_where=OPEN,
            sqlite_where=OPEN,
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    employee_id: Mapped[str] = mapped_column(
        ForeignKey("employees.subject"),
    )

    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )


class Order(Base):
    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(PLACE),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    shift_id: Mapped[int] = mapped_column(
        ForeignKey("shifts.id"),
        index=True,
    )

    kind: Mapped[str]

    table_number: Mapped[int | None]

    comment: Mapped[str]

    status: Mapped[str] = mapped_column(
        default="draft",
    )

    version: Mapped[int] = mapped_column(
        default=1,
    )

    cancel_reason: Mapped[str | None]

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    items: Mapped[list["OrderItem"]] = relationship(
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="OrderItem.id",
    )

    def transition(self, target: str) -> None:
        if target not in TRANSITIONS.get(self.status, set()):
            raise HTTPException(
                status_code=409,
                detail="Invalid order transition",
            )

        self.status = target

        self.version += 1

    @property
    def total(self) -> Decimal:
        return sum(
            (
                item.price * item.quantity
                for item in self.items
            ),
            Decimal("0.00"),
        )


class OrderItem(Base):
    __tablename__ = "order_items"

    __table_args__ = (
        CheckConstraint(
            "quantity BETWEEN 1 AND 999 AND price > 0",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"),
        index=True,
    )

    dish_id: Mapped[int] = mapped_column(
        ForeignKey("dishes.id"),
    )

    name: Mapped[str]

    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
    )

    recipe: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
    )

    quantity: Mapped[int]

    comment: Mapped[str]


Note = Annotated[
    str,
    Field(max_length=500),
]


class Line(Input):
    id: Id | None = None

    dish_id: Id

    quantity: int = Field(
        ge=1,
        le=999,
        strict=True,
    )

    comment: Note = ""


class Draft(Input):
    kind: Literal[
        "hall",
        "takeaway",
    ]

    table_number: Id | None = None

    comment: Note = ""

    items: list[Line] = Field(
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        ids = [
            item.id
            for item in self.items
            if item.id is not None
        ]

        if (
            (self.kind == "hall") != (self.table_number is not None)
            or len(ids) != len(set(ids))
        ):
            raise ValueError(
                "Invalid table or duplicate line",
            )

        return self


class Edit(Draft):
    version: Id


class View(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )


class ShiftView(View):
    id: int
    employee_id: str
    opened_at: datetime
    closed_at: datetime | None


class ItemView(View):
    id: int
    dish_id: int
    name: str
    price: Decimal
    recipe: list[dict[str, object]]
    quantity: int
    comment: str


class OrderView(View):
    id: int
    shift_id: int
    kind: str
    table_number: int | None
    comment: str
    status: str
    version: int
    cancel_reason: str | None
    created_at: datetime
    total: Decimal
    items: list[ItemView]


async def save(
    db: AsyncSession,
    order: Order,
    data: Draft,
) -> OrderView:
    old = {
        item.id: item
        for item in order.items
    }

    repo = MenuRepository(db)

    fresh = {}

    for key in sorted(
        {
            item.dish_id
            for item in data.items
            if item.id is None
        }
    ):
        await repo.get(
            Dish,
            key,
            shared=True,
        )

        fresh[key] = await repo.card(key)

    lines = []

    for line in data.items:
        if line.id is not None:
            if (
                line.id not in old
                or old[line.id].dish_id != line.dish_id
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Invalid order item",
                )

            item = old[line.id]

        else:
            dish = fresh[line.dish_id]

            item = OrderItem(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                recipe=[
                    dict(
                        ingredient_id=part.ingredient_id,
                        name=part.ingredient.name,
                        unit=part.ingredient.unit,
                        amount=str(part.amount),
                    )
                    for part in dish.recipe
                ],
            )

        item.quantity = line.quantity
        item.comment = line.comment

        lines.append(item)

    order.kind = data.kind

    order.table_number = data.table_number

    order.comment = data.comment

    order.items = lines

    db.add(order)

    await db.flush()

    return OrderView.model_validate(order)