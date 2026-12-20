import asyncio
import os
from decimal import Decimal
from time import perf_counter, time
from uuid import uuid4

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import event, select
from sqlalchemy.engine import Engine, make_url

from app.auth import ISSUER
from app.db import Resources
from app.main import create_app
from app.menu.models import Category, Dish, Ingredient, Recipe
from app.stock import Inventory

app = create_app()
settings = app.state.settings
if (
    make_url(settings.database_url).database != "cafe_load"
    or not settings.redis_url.endswith("/15")
    or os.getenv("CAFE_JWKS_URL") != "http://127.0.0.1:5812/_bench/keys"
):
    raise RuntimeError("Use the isolated load test configuration")

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
counters = {"sql_ms": 0.0, "audit_ms": 0.0, "audit_rows": 0}


@event.listens_for(Engine, "before_cursor_execute")
def before(conn, cursor, sql, params, context, many):
    context.bench_start = perf_counter()


@event.listens_for(Engine, "after_cursor_execute")
def after(conn, cursor, sql, params, context, many):
    elapsed = (perf_counter() - context.bench_start) * 1000
    counters["sql_ms"] += elapsed
    if sql.startswith("INSERT INTO audit_log"):
        counters["audit_ms"] += elapsed
        counters["audit_rows"] += 1


@app.get("/_bench/keys")
async def keys():
    return {"keys": [{**public, "kid": "bench", "alg": "RS256", "use": "sig"}]}


@app.post("/_bench/team")
async def team():
    now = int(time())
    result = {}
    for role in ("waiter", "cook"):
        name = f"bench-{role}-{uuid4().hex}"
        claims = dict(
            iss=ISSUER,
            aud="smart-cafe-api",
            azp="smart-cafe-swagger",
            typ="Bearer",
            sub=name,
            preferred_username=name,
            cafe_roles=[role],
            iat=now,
            exp=now + 3600,
        )
        result[role] = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "bench"})
    return result


@app.get("/_bench/stats")
async def stats():
    redis = app.state.resources.redis
    info = await redis.info("stats")
    get = (await redis.info("commandstats")).get("cmdstat_get", {})
    return dict(
        **counters,
        hits=info["keyspace_hits"],
        misses=info["keyspace_misses"],
        get_calls=get.get("calls", 0),
        get_us=get.get("usec", 0),
    )


async def seed():
    db = Resources(settings)
    try:
        async with db.uow() as session:
            if await session.scalar(select(Category.id).limit(1)):
                return
            session.add(Category(id=1, name="Bench"))
            for i in (1, 2):
                session.add(Ingredient(id=i, name=f"Ingredient {i}", unit="g"))
            await session.flush()
            for i, total in [(1, 1000000), (2, 10)]:
                session.add(Inventory(ingredient_id=i, total=Decimal(total)))
            for i in range(1, 22):
                session.add(
                    Dish(
                        id=i,
                        name=f"Dish {i:02}",
                        category_id=1,
                        price=Decimal("150.00"),
                        minutes=1,
                        recipe=[Recipe(ingredient_id=2 if i == 21 else 1, amount=1)],
                    )
                )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(seed())
    uvicorn.run(app, host="0.0.0.0", port=5812, access_log=False)
