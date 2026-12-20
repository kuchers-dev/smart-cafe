import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import requests

HOST = "http://127.0.0.1:5812" if os.getenv("LOAD_LOCAL") else "http://bench:5812"


def call(path, data=None, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    r = client.request(
        "GET" if data is None else "POST",
        HOST + path,
        json=data,
        headers=headers,
        allow_redirects=False,
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def stock():
    row = next(r for r in call("/api/stock") if r["ingredient_id"] == 2)
    return tuple(Decimal(row[k]) for k in ("total", "reserved", "free"))


def confirm(order):
    start.wait()
    r = requests.post(
        f"{HOST}/api/orders/{order['id']}/confirm",
        json={"version": order["version"]},
        timeout=20,
        allow_redirects=False,
        headers={"Authorization": auth, "Idempotency-Key": "confirm"},
    )
    body = r.json()
    if r.status_code == 200 and body["status"] == "confirmed":
        return 200
    if r.status_code == 409 and body["error"]["shortages"]:
        return 409
    raise RuntimeError(f"Unexpected confirmation: HTTP {r.status_code}")


if __name__ == "__main__":
    with requests.Session() as client:
        auth = "Bearer " + call("/_bench/team", {})["waiter"]
        client.headers["Authorization"] = auth
        if stock() != (10, 0, 10):
            raise RuntimeError("Start with ten free portions")
        shift = call("/api/shifts", {})["id"]
        try:
            data = {"kind": "takeaway", "items": [{"dish_id": 21, "quantity": 1}]}
            orders = [call("/api/orders", data) for _ in range(100)]
            start = Barrier(100, timeout=15)
            with ThreadPoolExecutor(max_workers=100) as pool:
                counts = Counter(pool.map(confirm, orders))
            during = stock()
            print(dict(counts), "stock:", during)
            if counts != {200: 10, 409: 90} or during != (10, 10, 0):
                raise RuntimeError("Reservation invariant failed")
        finally:
            for order in call("/api/orders"):
                if order["status"] == "confirmed":
                    call(
                        f"/api/orders/{order['id']}/cancel",
                        {"version": order["version"], "reason": "test cleanup"},
                        "cancel",
                    )
            call(f"/api/shifts/{shift}/close", {})
        if stock() != (10, 0, 10):
            raise RuntimeError("Reservations were not released")
        print("PASS: 10 confirmed, 90 shortages, all reservations released")
