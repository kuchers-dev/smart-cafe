from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.menu.models import (
    Category,
    Dish,
    Ingredient,
    Named,
    Recipe,
    Tag,
)

CATALOG: dict[str, type[Named]] = {
    "categories": Category,
    "ingredients": Ingredient,
    "tags": Tag,
}

Sort = Literal[
    "name",
    "price",
    "minutes",
]

CARDS = select(Dish).options(
    selectinload(Dish.category),
    selectinload(Dish.tags),
    selectinload(Dish.recipe).selectinload(
        Recipe.ingredient,
    ),
)


class MenuRepository:
    def __init__(
        self,
        session: AsyncSession,
    ) -> None:
        self.session = session

    async def get[T: Named](
        self,
        model: type[T],
        key: int,
        *,
        shared: bool = False,
    ) -> T:
        query = (
            select(model)
            .where(model.id == key)
            .with_for_update(read=shared)
        )

        row = await self.session.scalar(query)

        if row is None or row.archived:
            raise HTTPException(
                status_code=404,
                detail="Active entry not found",
            )

        return row

    async def card(
        self,
        key: int,
    ) -> Dish:
        query = (
            CARDS
            .where(Dish.id == key)
            .execution_options(
                populate_existing=True,
            )
        )

        row = await self.session.scalar(query)

        if row is None or row.archived:
            raise HTTPException(
                status_code=404,
                detail="Dish not found",
            )

        return row

    async def search(
        self,
        q: str,
        category_id: int | None,
        tag_id: int | None,
        sort: Sort,
        desc: bool,
        offset: int,
        limit: int,
        archived: bool,
    ) -> list[Dish]:
        query = CARDS.where(
            Dish.archived == archived,
        )

        if q:
            query = query.where(
                Dish.name.icontains(
                    q,
                    autoescape=True,
                ),
            )

        if category_id:
            query = query.where(
                Dish.category_id == category_id,
            )

        if tag_id:
            query = query.where(
                Dish.tags.any(
                    Tag.id == tag_id,
                ),
            )

        column = {
            "name": Dish.name,
            "price": Dish.price,
            "minutes": Dish.minutes,
        }[sort]

        query = query.order_by(
            column.desc() if desc else column.asc(),
            Dish.id,
        )

        result = await self.session.scalars(
            query.offset(offset).limit(limit),
        )

        return list(result)