from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Request,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.employees import Current
from app.db import Resources
from app.menu.models import Dish, Ingredient
from app.menu.repository import MenuRepository
from app.menu.schemas import Id
from app.stock import (
    Availability,
    Event,
    Inventory,
    Manual,
    Movement,
    Operation,
    Stock,
    Stop,
    availability,
    change,
    require,
    stock,
)

router = APIRouter(
    prefix="/api/stock",
    tags=["Stock"],
)


async def transaction(
    request: Request,
    user: Current,
) -> AsyncIterator[AsyncSession]:
    resources: Resources = request.app.state.resources

    async with resources.uow() as session:
        yield session


DB = Annotated[
    AsyncSession,
    Depends(transaction),
]


@router.get("")
async def balances(
    db: DB,
) -> list[Stock]:
    query = (
        select(
            Ingredient,
            Inventory,
        )
        .outerjoin(Inventory)
        .where(
            Ingredient.archived.is_(False),
        )
        .order_by(
            Ingredient.id,
        )
    )

    return [
        stock(item, row)
        for item, row in await db.execute(query)
    ]


@router.post("/movements", status_code=201)
async def move(
    data: Operation,
    user: Current,
    db: DB,
) -> Stock:
    return await change(
        db,
        user,
        data,
    )


@router.get("/movements")
async def history(
    user: Current,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ingredient_id: Id | None = None,
) -> list[Event]:
    require(
        user,
        "manager",
        "admin",
        "security",
    )

    query = (
        select(Movement)
        .order_by(
            Movement.id.desc(),
        )
        .limit(limit)
    )

    if ingredient_id:
        query = query.where(
            Movement.ingredient_id == ingredient_id,
        )

    return [
        Event.model_validate(event)
        for event in await db.scalars(query)
    ]


@router.get("/availability")
async def dishes(
    db: DB,
    only_stopped: bool = False,
) -> list[Availability]:
    return await availability(
        db,
        only_stopped,
    )


@router.put("/stop/{dish_id}", status_code=204)
async def stop(
    dish_id: Id,
    data: Manual,
    user: Current,
    db: DB,
) -> None:
    require(
        user,
        "manager",
        "admin",
    )

    await MenuRepository(db).get(
        Dish,
        dish_id,
    )

    row = await db.get(
        Stop,
        dish_id,
    )

    if data.stopped:
        if row and row.reason == data.reason:
            return

        if not row:
            row = Stop(
                dish_id=dish_id,
            )

            db.add(row)

        row.reason = data.reason

    elif row:
        await db.delete(row)

    else:
        return

    db.add(
        Movement(
            actor=user.sub,
            kind="stop" if data.stopped else "resume",
            dish_id=dish_id,
            reason=data.reason,
        ),
    )

    await db.flush()