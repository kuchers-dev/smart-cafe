import asyncio
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from math import ceil
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException
from sqlalchemy import select, text

from app.api.employees import Current
from app.api.stock import DB
from app.menu.models import Dish, Ingredient, Recipe
from app.menu.schemas import Id
from app.reports import BASE, MSK
from app.stock import MAX, Inventory, availability, require, stock

router = APIRouter(prefix="/api/insights", tags=["Insights"])
DAY = timedelta(days=1)


@router.get("/suggest/{dish_id}")
async def suggest(dish_id: Id, user: Current, db: DB) -> dict[str, Any]:
    require(user, "waiter", "manager", "admin")
    source = await db.get(Dish, dish_id)
    if not source or source.archived:
        raise HTTPException(404, "Dish not found")
    now = datetime.now(MSK)
    query = (
        BASE
        + """
        SELECT dish_id, count(DISTINCT id) AS sold,
            count(DISTINCT id) FILTER (WHERE id IN
                (SELECT id FROM lines WHERE dish_id=:dish)) AS pairs
        FROM lines GROUP BY dish_id
    """
    )
    params = dict(lo=now - 90 * DAY, hi=now, shift=None, dish=dish_id)
    sales = {r.dish_id: (r.pairs, r.sold) for r in await db.execute(text(query), params)}
    parts: dict[int, set[int]] = defaultdict(set)
    for key, item in await db.execute(select(Recipe.dish_id, Recipe.ingredient_id)):
        parts[key].add(item)
    categories = dict((await db.execute(select(Dish.id, Dish.category_id))).tuples().all())
    extras: list[dict[str, Any]] = []
    replacements: list[dict[str, Any]] = []
    for card in await availability(db, False):
        key = card.dish_id
        if key == dish_id or card.stopped:
            continue
        pairs, sold = sales.get(key, (0, 0))
        info = dict(dish_id=key, name=card.name)
        if sold:
            extras.append(dict(**info, pairs=pairs, sold=sold))
        if categories.get(key) == source.category_id:
            common = len(parts[key] & parts[dish_id])
            similarity = common / max(1, len(parts[key] | parts[dish_id]))
            replacements.append(dict(**info, similarity=round(similarity, 3)))
    extras.sort(key=lambda x: (-x["pairs"], -x["sold"]))
    replacements.sort(key=lambda x: -x["similarity"])
    return {"upsell": extras[:5], "alternatives": replacements[:5]}


def estimate(series: list[int], days: int, first: int = 1) -> list[int]:
    if not series:
        return []
    result = []
    for offset in range(first, first + days):
        sample = series[(len(series) + offset) % 7 :: 7] if len(series) >= 7 else series
        result.append(ceil(sum(sample) / len(sample)))
    return result


@router.get("/forecast")
async def forecast(user: Current, db: DB, days: Literal["1", "7"] = "7") -> dict[str, Any]:
    require(user, "manager", "admin")
    today = datetime.now(MSK).replace(hour=0, minute=0, second=0, microsecond=0)
    query = (
        BASE
        + """
        SELECT (sold_at AT TIME ZONE 'Europe/Moscow')::date AS day,
               dish_id, sum(quantity) AS qty
        FROM lines GROUP BY 1, 2
        UNION ALL
        SELECT (sold_at AT TIME ZONE 'Europe/Moscow')::date, 0, count(*)
        FROM sales GROUP BY 1
    """
    )
    params = dict(lo=today - 28 * DAY, hi=today, shift=None)
    history: dict[int, list[int]] = defaultdict(lambda: [0] * 28)
    n = 0
    for row in await db.execute(text(query), params):
        age = (today.date() - row.day).days
        history[row.dish_id][-age] = int(row.qty)
        n = max(n, age)
    orders = history.pop(0, [])[-n:]
    mae = None
    if n >= 14:
        predicted = estimate(orders[:-7], 7, first=0)
        mae = round(sum(abs(a - b) for a, b in zip(predicted, orders[-7:], strict=True)) / 7, 2)
    demand: Counter[int] = Counter()
    dishes = []
    for dish in await db.scalars(select(Dish).where(~Dish.archived).order_by(Dish.id)):
        if dish.id in history:
            series = history[dish.id][-n:]
            daily = estimate(series, int(days))
            demand[dish.id] = sum(daily)
            dishes.append(dict(dish_id=dish.id, name=dish.name, daily=daily))
    needed: dict[int, Decimal] = defaultdict(Decimal)
    for part in await db.scalars(select(Recipe)):
        needed[part.ingredient_id] += part.amount * demand[part.dish_id]
    purchases = []
    for item, row in await db.execute(
        select(Ingredient, Inventory)
        .outerjoin(Inventory)
        .where(~Ingredient.archived)
        .order_by(Ingredient.id)
    ):
        free = stock(item, row).free
        if needed[item.id] > free:
            purchases.append(
                dict(
                    ingredient_id=item.id,
                    name=item.name,
                    unit=item.unit,
                    need=str(needed[item.id]),
                    free=str(free),
                    buy=str(needed[item.id] - free),
                )
            )
    dates = [(today + DAY * i).date() for i in range(1, int(days) + 1)]
    return dict(
        history_days=n,
        dates=dates,
        orders=estimate(orders, int(days)),
        orders_mae=mae,
        dishes=dishes,
        purchases=purchases,
    )


@router.get("/anomalies")
async def anomalies(user: Current, db: DB) -> list[dict[str, Any]]:
    require(user, "manager", "admin", "security")
    query = """
        WITH actions AS (
            SELECT actor, 'cancel' AS kind, NULL::integer AS ingredient_id,
                   created_at, 1::numeric AS qty
            FROM order_events WHERE action IN ('cancel','abort')
            UNION ALL
            SELECT actor, 'write_off', ingredient_id, created_at, -delta
            FROM stock_movements WHERE kind='write_off'
        )
        SELECT actor, kind, ingredient_id,
               count(*) FILTER (WHERE created_at >= :cut) AS operations,
               sum(qty) FILTER (WHERE created_at >= :cut) AS recent,
               coalesce(sum(qty) FILTER (WHERE created_at < :cut),0)/28 AS baseline
        FROM actions WHERE created_at >= :lo AND created_at < :hi
        GROUP BY actor, kind, ingredient_id
        HAVING count(*) FILTER (WHERE created_at >= :cut) > 0
        ORDER BY actor, kind, ingredient_id
    """
    now = datetime.now(MSK)
    rows = await db.execute(text(query), dict(lo=now - 29 * DAY, cut=now - DAY, hi=now))
    return [
        dict(r._mapping)
        for r in rows
        if r.recent > 3 * r.baseline
        and (r.operations >= 3 or (r.kind == "write_off" and r.baseline > 0))
    ]


UNITS = {"г": "g", "мл": "ml", "шт": "pcs", "кг": "g", "л": "ml", "kg": "g", "l": "ml"}
lock = asyncio.Lock()


async def recognize(image: bytes) -> str:
    if not image.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise HTTPException(422, "PNG or JPEG required")
    if lock.locked():
        raise HTTPException(429, "OCR busy")
    async with lock:
        try:
            process = await asyncio.create_subprocess_exec(
                "prlimit",
                "--as=536870912",
                "--cpu=8",
                "--",
                "tesseract",
                "stdin",
                "stdout",
                "-l",
                "rus+eng",
                "--psm",
                "6",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={"PATH": "/usr/bin:/bin", "OMP_THREAD_LIMIT": "1"},
            )
        except OSError as exc:
            raise HTTPException(503, "OCR unavailable") from exc
        try:
            output, _ = await asyncio.wait_for(process.communicate(image), 12)
        except TimeoutError as exc:
            raise HTTPException(504, "OCR timeout") from exc
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode or not output.strip():
            raise HTTPException(422, "Unreadable invoice")
        return output.decode("utf-8", errors="replace")


@router.post("/invoice")
async def invoice(
    user: Current,
    db: DB,
    image: Annotated[
        bytes, Body(media_type="application/octet-stream", json_schema_extra={"format": "binary"})
    ],
) -> list[dict[str, Any]]:
    require(user, "manager")
    raw = await recognize(image)
    catalog: dict[str, list[Ingredient]] = defaultdict(list)
    for item in await db.scalars(select(Ingredient).where(~Ingredient.archived)):
        catalog[item.name.casefold()].append(item)
    result = []
    for line in raw.splitlines():
        entry: dict[str, Any] = {"line": line, "delivery": None}
        result.append(entry)
        match = re.fullmatch(
            r"(.+?)\s+([0-9]{1,9}(?:[.,][0-9]{1,3})?)\s*([a-zа-я]+)\.?", line.strip().casefold()
        )
        if not match:
            continue
        name, value, unit = match.groups()
        amount = Decimal(value.replace(",", ".")) * (1000 if unit in {"kg", "кг", "л", "l"} else 1)
        if len(catalog[name]) != 1 or not 0 < amount <= MAX:
            continue
        item = catalog[name][0]
        if UNITS.get(unit, unit) == item.unit and (item.unit != "pcs" or amount % 1 == 0):
            entry["delivery"] = dict(
                kind="delivery", ingredient_id=item.id, amount=str(amount), reason="Invoice"
            )
    return result
