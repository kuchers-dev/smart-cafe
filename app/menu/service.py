from fastapi import HTTPException
from sqlalchemy import select

from app.menu.models import (
    Category,
    Dish,
    DishTag,
    Ingredient,
    Named,
    Recipe,
    Tag,
)
from app.menu.repository import CATALOG, MenuRepository
from app.menu.schemas import DishInput, Entry, Kind
from app.stock import Inventory


class MenuService:
    def __init__(
        self,
        repo: MenuRepository,
    ) -> None:
        self.repo = repo
        self.db = repo.session

    async def save_entry(
        self,
        kind: Kind,
        data: Entry,
        key: int | None = None,
    ) -> Named:
        model = CATALOG[kind]

        if (model is Ingredient) != (data.unit is not None):
            raise HTTPException(
                status_code=422,
                detail="Unit required only for ingredients",
            )

        row = (
            model()
            if key is None
            else await self.repo.get(model, key)
        )

        if isinstance(row, Ingredient) and data.unit:
            if key is not None and row.unit != data.unit:
                raise HTTPException(
                    status_code=409,
                    detail="Unit cannot change",
                )

            row.unit = data.unit

        row.name = data.name

        self.db.add(row)

        await self.db.flush()

        return row

    async def save_dish(
        self,
        data: DishInput,
        key: int | None = None,
    ) -> Dish:
        dish = (
            Dish()
            if key is None
            else await self.repo.get(Dish, key)
        )

        await self.repo.get(
            Category,
            data.category_id,
            shared=True,
        )

        tags = [
            await self.repo.get(
                Tag,
                tag_id,
                shared=True,
            )
            for tag_id in sorted(data.tag_ids)
        ]

        parts = []

        for part in sorted(
            data.recipe,
            key=lambda p: p.ingredient_id,
        ):
            item = await self.repo.get(
                Ingredient,
                part.ingredient_id,
                shared=True,
            )

            if item.unit == "pcs" and part.amount % 1:
                raise HTTPException(
                    status_code=422,
                    detail="Pieces must be whole",
                )

            parts.append(
                Recipe(
                    ingredient_id=item.id,
                    amount=part.amount,
                ),
            )

        if key is not None:
            await self.repo.card(key)

        dish.name = data.name
        dish.category_id = data.category_id
        dish.price = data.price
        dish.minutes = data.minutes

        dish.photo_url = (
            str(data.photo_url)
            if data.photo_url
            else None
        )

        dish.tags = tags
        dish.recipe = parts

        self.db.add(dish)

        await self.db.flush()

        return await self.repo.card(dish.id)

    async def archive(
        self,
        kind: Kind,
        key: int,
    ) -> None:
        row = await self.repo.get(
            CATALOG[kind],
            key,
        )

        query = select(Dish.id).where(
            Dish.archived.is_(False),
        )

        if kind == "categories":
            query = query.where(
                Dish.category_id == key,
            )

        elif kind == "ingredients":
            balance = await self.db.get(
                Inventory,
                key,
            )

            if balance and balance.total:
                raise HTTPException(
                    status_code=409,
                    detail="Ingredient has stock",
                )

            query = query.join(Recipe).where(
                Recipe.ingredient_id == key,
            )

        else:
            query = query.join(DishTag).where(
                DishTag.tag_id == key,
            )

        if await self.db.scalar(query.limit(1)) is not None:
            raise HTTPException(
                status_code=409,
                detail="Used by an active dish",
            )

        row.archived = True