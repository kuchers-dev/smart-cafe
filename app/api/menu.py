from collections.abc import AsyncIterator
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.api.employees import Current
from app.db import Resources
from app.live import Epoch, cached
from app.menu.models import Dish
from app.menu.repository import CATALOG, MenuRepository, Sort
from app.menu.schemas import Card, DishInput, Entry, Id, Item, Kind
from app.menu.service import MenuService

router = APIRouter(prefix="/api/menu", tags=["Menu"])


async def service(request: Request, user: Current) -> AsyncIterator[MenuService]:
    if request.method != "GET" and "admin" not in user.cafe_roles:
        raise HTTPException(403, "Admin required")

    db: Resources = request.app.state.resources

    try:
        async with db.uow() as session:
            session.info["redis"] = getattr(db, "redis", None)

            yield MenuService(MenuRepository(session))

            if request.method != "GET":
                await session.execute(
                    update(Epoch)
                    .where(Epoch.id == 1)
                    .values(value=uuid4().hex)
                )

    except IntegrityError as exc:
        raise HTTPException(409, "Menu data conflict") from exc


Menu = Annotated[MenuService, Depends(service)]

Limit = Annotated[int, Query(ge=1, le=100)]

Offset = Annotated[int, Query(ge=0, le=1000000)]


@router.get("/dishes")
async def dishes(
    menu: Menu,
    user: Current,
    q: Annotated[str, Query(max_length=100)] = "",
    category_id: Id | None = None,
    tag_id: Id | None = None,
    sort: Sort = "name",
    desc: bool = False,
    offset: Offset = 0,
    limit: Limit = 20,
    archived: bool = False,
) -> list[Card]:
    if archived and "admin" not in user.cafe_roles:
        raise HTTPException(403, "Admin required")

    if q and user.cafe_roles == {"security"}:
        raise HTTPException(403, "Search not allowed")

    async def load() -> list[Card]:
        rows = await menu.repo.search(
            q,
            category_id,
            tag_id,
            sort,
            desc,
            offset,
            limit,
            archived,
        )

        return [Card.model_validate(row) for row in rows]

    return await cached(
        menu.db,
        (
            "dishes",
            q,
            category_id,
            tag_id,
            sort,
            desc,
            offset,
            limit,
            archived,
        ),
        TypeAdapter(list[Card]),
        load,
    )


@router.get("/dishes/{key}")
async def dish(key: Id, menu: Menu) -> Card:
    async def load() -> Card:
        return Card.model_validate(await menu.repo.card(key))

    return await cached(
        menu.db,
        ("dish", key),
        TypeAdapter(Card),
        load,
    )


@router.post("/dishes", status_code=201)
async def add_dish(data: DishInput, menu: Menu) -> Card:
    return Card.model_validate(await menu.save_dish(data))


@router.put("/dishes/{key}")
async def edit_dish(key: Id, data: DishInput, menu: Menu) -> Card:
    return Card.model_validate(await menu.save_dish(data, key))


@router.delete("/dishes/{key}", status_code=204)
async def archive_dish(key: Id, menu: Menu) -> None:
    row = await menu.repo.get(Dish, key)

    row.archived = True

    await menu.db.flush()


@router.get("/{kind}")
async def entries(
    kind: Kind,
    menu: Menu,
    offset: Offset = 0,
    limit: Limit = 20,
) -> list[Item]:
    async def load() -> list[Item]:
        model = CATALOG[kind]

        query = select(model).where(model.archived.is_(False)).order_by(model.name)

        rows = await menu.db.scalars(
            query.offset(offset).limit(limit)
        )

        return [Item.model_validate(row) for row in rows]

    return await cached(
        menu.db,
        ("entries", kind, offset, limit),
        TypeAdapter(list[Item]),
        load,
    )


@router.get("/{kind}/{key}")
async def entry(kind: Kind, key: Id, menu: Menu) -> Item:
    async def load() -> Item:
        model = CATALOG[kind]

        row = await menu.db.get(model, key)

        if row is None or row.archived:
            raise HTTPException(404, "Entry not found")

        return Item.model_validate(row)

    return await cached(
        menu.db,
        ("entry", kind, key),
        TypeAdapter(Item),
        load,
    )


@router.post("/{kind}", status_code=201)
async def add_entry(kind: Kind, data: Entry, menu: Menu) -> Item:
    return Item.model_validate(await menu.save_entry(kind, data))


@router.put("/{kind}/{key}")
async def edit_entry(
    kind: Kind,
    key: Id,
    data: Entry,
    menu: Menu,
) -> Item:
    return Item.model_validate(await menu.save_entry(kind, data, key))


@router.delete("/{kind}/{key}", status_code=204)
async def archive_entry(kind: Kind, key: Id, menu: Menu) -> None:
    await menu.archive(kind, key)