from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.employees import Current
from app.db import Resources
from app.menu.schemas import Id
from app.orders import (
    Draft,
    Edit,
    Line,
    Order,
    OrderView,
    Shift,
    ShiftView,
    save,
)

router = APIRouter(
    prefix="/api",
    tags=["Shifts and orders"],
)


async def transaction(
    request: Request,
    user: Current,
) -> AsyncIterator[AsyncSession]:
    if user.cafe_roles.isdisjoint({"waiter", "manager"}):
        raise HTTPException(
            status_code=403,
            detail="Waiter or manager required",
        )

    resources: Resources = request.app.state.resources

    async with resources.uow() as session:
        yield session


DB = Annotated[
    AsyncSession,
    Depends(transaction),
]


async def current(
    db: DB,
    employee: str,
) -> Shift:
    shift = await db.scalar(
        select(Shift)
        .where(
            Shift.employee_id == employee,
            Shift.closed_at.is_(None),
        )
        .with_for_update()
    )

    if shift is None:
        raise HTTPException(
            status_code=409,
            detail="Open a shift first",
        )

    return shift


@router.post("/shifts", status_code=201)
async def start(
    user: Current,
    db: DB,
) -> ShiftView:
    shift = Shift(
        employee_id=user.sub,
    )

    db.add(shift)

    try:
        await db.flush()

    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Shift already open",
        ) from exc

    return ShiftView.model_validate(shift)


@router.get("/shifts/current")
async def mine(
    user: Current,
    db: DB,
) -> ShiftView:
    return ShiftView.model_validate(
        await current(db, user.sub),
    )


@router.post("/shifts/{key}/close")
async def close(
    key: Id,
    user: Current,
    db: DB,
) -> ShiftView:
    shift = await current(
        db,
        user.sub,
    )

    if shift.id != key:
        raise HTTPException(
            status_code=409,
            detail="Not your current shift",
        )

    rows = await db.scalars(
        select(Order)
        .where(Order.shift_id == key)
        .with_for_update()
    )

    for order in rows:
        if order.status == "draft":
            order.transition("cancelled")

            order.cancel_reason = "shift_closed"

        elif order.status not in {
            "completed",
            "cancelled",
        }:
            raise HTTPException(
                status_code=409,
                detail="Unfinished orders",
            )

    shift.closed_at = datetime.now(UTC)

    await db.flush()

    return ShiftView.model_validate(shift)


@router.post("/orders", status_code=201)
async def create(
    data: Draft,
    user: Current,
    db: DB,
) -> OrderView:
    shift = await current(
        db,
        user.sub,
    )

    return await save(
        db,
        Order(
            shift_id=shift.id,
            items=[],
        ),
        data,
    )


@router.get("/orders")
async def orders(
    user: Current,
    db: DB,
    shift_id: Id | None = None,
) -> list[OrderView]:
    key = shift_id or (
        await current(db, user.sub)
    ).id

    query = (
        select(Order)
        .join(Shift)
        .where(Order.shift_id == key)
    )

    if "manager" not in user.cafe_roles:
        query = query.where(
            Shift.employee_id == user.sub,
        )

    rows = await db.scalars(
        query.options(
            selectinload(Order.items),
        ).order_by(
            Order.id,
        ),
    )

    return [
        OrderView.model_validate(row)
        for row in rows
    ]


async def find(
    key: Id,
    user: Current,
    db: DB,
    edit: bool = False,
) -> Order:
    query = (
        select(Order)
        .select_from(Order)
        .join(Shift)
        .where(Order.id == key)
    )

    if "manager" not in user.cafe_roles:
        query = query.where(
            Shift.employee_id == user.sub,
        )

    if edit:
        lock = query.with_only_columns(
            Shift.id,
            maintain_column_froms=True,
        )

        lock = lock.where(
            Shift.closed_at.is_(None),
        ).with_for_update(
            of=Shift,
        )

        if await db.scalar(lock) is None:
            raise HTTPException(
                status_code=404,
                detail="No open shift for this order",
            )

        query = query.with_for_update(
            of=Order,
        )

    else:
        query = query.with_for_update(
            read=True,
            of=Order,
        )

    order = await db.scalar(
        query.options(
            selectinload(Order.items),
        ),
    )

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    return order


@router.get("/orders/{key}")
async def read(
    key: Id,
    user: Current,
    db: DB,
) -> OrderView:
    return OrderView.model_validate(
        await find(
            key,
            user,
            db,
        ),
    )


@router.put("/orders/{key}")
async def update(
    key: Id,
    data: Edit,
    user: Current,
    db: DB,
) -> OrderView:
    order = await find(
        key,
        user,
        db,
        edit=True,
    )

    if (
        order.status != "draft"
        or data.version != order.version
    ):
        raise HTTPException(
            status_code=409,
            detail="Refresh draft",
        )

    order.version += 1

    return await save(
        db,
        order,
        data,
    )


@router.post("/orders/{key}/duplicate", status_code=201)
async def duplicate(
    key: Id,
    user: Current,
    db: DB,
) -> OrderView:
    shift = await current(
        db,
        user.sub,
    )

    source = await find(
        key,
        user,
        db,
    )

    data = Draft(
        kind="hall" if source.kind == "hall" else "takeaway",
        table_number=source.table_number,
        comment=source.comment,
        items=[
            Line(
                dish_id=item.dish_id,
                quantity=item.quantity,
                comment=item.comment,
            )
            for item in source.items
        ],
    )

    return await save(
        db,
        Order(
            shift_id=shift.id,
            items=[],
        ),
        data,
    )