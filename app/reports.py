import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from io import StringIO
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import text

from app.api.employees import Current
from app.db import Resources
from app.menu.schemas import Id
from app.stock import require

router = APIRouter(prefix="/api/reports", tags=["Reports"])

MSK = timezone(timedelta(hours=3))

Report = Literal[
    "summary",
    "daily",
    "orders",
    "dishes",
    "categories",
    "waiters",
    "cancellations",
    "ingredients",
    "preparation",
]

BASE = """
WITH scoped AS (
    SELECT o.*, s.employee_id, s.closed_at
    FROM orders o JOIN shifts s ON s.id = o.shift_id
    WHERE CAST(:shift AS integer) IS NULL OR o.shift_id = :shift
), events AS (
    SELECT e.* FROM order_events e JOIN scoped o ON o.id = e.order_id
    WHERE e.created_at >= :lo AND e.created_at < :hi
), sales AS (
    SELECT o.id, o.employee_id, MIN(e.created_at) AS sold_at
    FROM scoped o JOIN events e ON e.order_id = o.id
    WHERE e.action = 'complete' AND o.status = 'completed'
    GROUP BY o.id, o.employee_id
), lines AS (
    SELECT s.*, i.dish_id, i.quantity, i.price * i.quantity AS amount
    FROM sales s JOIN order_items i ON i.order_id = s.id
), checks AS (
    SELECT id, employee_id, sold_at, SUM(amount) AS amount
    FROM lines GROUP BY id, employee_id, sold_at
)
"""

TOTALS = """
    COUNT(*) AS completed,
    COALESCE(SUM(amount), 0.00) AS revenue,
    COALESCE(ROUND(AVG(amount), 2), 0.00) AS average_check
"""

RANKING = """
    SUM(l.quantity) AS portions, SUM(l.amount) AS revenue,
    DENSE_RANK() OVER (ORDER BY SUM(l.quantity) DESC) AS popularity
"""

SQL = {
    "summary": "SELECT " + TOTALS + " FROM checks",

    "daily": """
        SELECT CAST(sold_at AT TIME ZONE 'Europe/Moscow' AS date) AS day,
    """
    + TOTALS
    + " FROM checks GROUP BY 1 ORDER BY 1",

    "orders": """
        SELECT status, COUNT(*) AS orders FROM scoped
        WHERE created_at >= :lo AND created_at < :hi
        GROUP BY status ORDER BY status
    """,

    "dishes": "SELECT d.id AS dish_id, d.name, "
    + RANKING
    + """
        FROM lines l JOIN dishes d ON d.id = l.dish_id
        GROUP BY d.id, d.name ORDER BY popularity, d.id
    """,

    "categories": "SELECT c.id AS category_id, c.name, "
    + RANKING
    + """
        FROM lines l JOIN dishes d ON d.id = l.dish_id
        JOIN categories c ON c.id = d.category_id
        GROUP BY c.id, c.name ORDER BY popularity, c.id
    """,

    "waiters": "SELECT e.subject, e.username, "
    + TOTALS
    + """
        FROM checks k JOIN employees e ON e.subject = k.employee_id
        GROUP BY e.subject, e.username ORDER BY revenue DESC, e.subject
    """,

    "cancellations": """
        SELECT kind, reason, COUNT(*) AS operations FROM (
            SELECT CASE WHEN response->>'status' = 'cancelled' THEN 'full'
                        ELSE 'item' END AS kind, payload->>'reason' AS reason
            FROM events WHERE action IN ('cancel', 'abort')
            UNION ALL
            SELECT 'automatic', 'shift_closed' FROM scoped o
            WHERE o.status = 'cancelled' AND o.cancel_reason = 'shift_closed'
              AND o.closed_at >= :lo AND o.closed_at < :hi
              AND NOT EXISTS (
                  SELECT 1 FROM order_events e WHERE e.order_id = o.id
                    AND e.response->>'status' = 'cancelled'
              )
        ) cancellations GROUP BY kind, reason ORDER BY operations DESC, kind, reason
    """,

    "ingredients": """
        SELECT i.id AS ingredient_id, i.name, i.unit,
               ROUND(SUM(-CAST(p.value AS numeric)), 3) AS used
        FROM events e CROSS JOIN LATERAL json_each_text(e.changes) p
        JOIN ingredients i ON i.id = CAST(p.key AS integer)
        WHERE e.action = 'start'
        GROUP BY i.id, i.name, i.unit ORDER BY i.name, i.id
    """,

    "preparation": """
        SELECT d.id AS dish_id, d.name, p.station, COUNT(*) AS positions,
               ROUND(AVG(EXTRACT(EPOCH FROM p.ready_at - p.started_at)) / 60, 2)
                   AS average_minutes
        FROM preparations p JOIN order_items i ON i.id = p.item_id
        JOIN scoped o ON o.id = i.order_id JOIN dishes d ON d.id = i.dish_id
        WHERE p.ready_at >= :lo AND p.ready_at < :hi
        GROUP BY d.id, d.name, p.station ORDER BY average_minutes DESC, d.id, p.station
    """,
}


def cell(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value

    return value


@router.get(
    "/{kind}",
    response_model=list[dict[str, object]],
    responses={200: {"content": {"text/csv": {}}}},
)
async def report(
    request: Request,
    user: Current,
    kind: Report,
    date_from: date,
    date_to: date,
    shift_id: Id | None = None,
    format: Literal["json", "csv"] = "json",
) -> list[dict[str, object]] | Response:
    require(user, "manager", "admin")

    if not 0 <= (date_to - date_from).days < 366 or date_to == date.max:
        raise HTTPException(422, "Select 1 to 366 days")

    params = {
        "lo": datetime.combine(date_from, time.min, MSK),
        "hi": datetime.combine(date_to + timedelta(days=1), time.min, MSK),
        "shift": shift_id,
    }

    db: Resources = request.app.state.resources

    async with db.uow() as session:
        result = await session.execute(
            text(BASE + SQL[kind]),
            params,
        )

        columns = list(result.keys())

        rows = [dict(row) for row in result.mappings()]

    if format == "json":
        return [
            {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in row.items()
            }
            for row in rows
        ]

    output = StringIO(newline="")

    writer = csv.writer(output, delimiter=";")

    writer.writerow(columns)

    for row in rows:
        writer.writerow(cell(row[k]) for k in columns)

    filename = f"{kind}_{date_from}_{date_to}.csv"

    return Response(
        output.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )