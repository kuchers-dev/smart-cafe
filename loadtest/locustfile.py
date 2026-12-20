import csv
import json
import os
from pathlib import Path
from uuid import uuid4

import requests
from locust import HttpUser, between, events, task
from locust.exception import StopUser
from locust.stats import StatsCSV

HOST = "http://127.0.0.1:5812" if os.getenv("LOAD_LOCAL") else "http://bench:5812"


def snapshot():
    r = requests.get(HOST + "/_bench/stats", timeout=5, allow_redirects=False)
    r.raise_for_status()
    return r.json()


@events.test_start.add_listener
def start(environment, **kwargs):
    environment.baseline = snapshot()


@events.test_stop.add_listener
def stop(environment, **kwargs):
    try:
        delta = {k: v - environment.baseline[k] for k, v in snapshot().items()}
        total = environment.stats.total
        metrics = {
            "requests": total.num_requests,
            "failures": total.num_failures,
            "completed": environment.stats.get("complete", "POST").num_requests
            - environment.stats.get("complete", "POST").num_failures,
            "rps": round(total.total_rps, 2),
            "p50_ms": total.get_response_time_percentile(0.50),
            "p95_ms": total.get_response_time_percentile(0.95),
            "p99_ms": total.get_response_time_percentile(0.99),
            "redis_hits": delta["hits"],
            "redis_misses": delta["misses"],
            "redis_get_calls": delta["get_calls"],
            "redis_get_avg_us": round(delta["get_us"] / max(1, delta["get_calls"]), 2),
            "audit_inserts": delta["audit_rows"],
            "audit_insert_avg_ms": round(delta["audit_ms"] / max(1, delta["audit_rows"]), 3),
            "audit_sql_pct": round(100 * delta["audit_ms"] / max(0.001, delta["sql_ms"]), 2),
        }
        print(json.dumps(metrics), flush=True)
        if environment.parsed_options.csv_prefix:
            prefix = environment.parsed_options.csv_prefix
            with open(prefix + "_final.csv", "w", encoding="utf-8-sig", newline="") as out:
                StatsCSV(environment, [0.50, 0.95, 0.99]).requests_csv(csv.writer(out))
            path = Path(prefix + "_metrics.json")
            path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        if not total.num_requests or total.num_failures:
            environment.process_exit_code = 1
    except Exception:
        environment.process_exit_code = 1
        raise


class Cafe(HttpUser):
    abstract = True
    host = HOST
    wait_time = between(0.5, 1.5)

    def on_start(self):
        if self.client.base_url != HOST:
            raise StopUser()
        self.tokens = self.call("POST", "/_bench/team", "fixture", role=None)

    def call(self, method, path, name, data=None, expected=200, state=None, role="waiter"):
        headers = {"Authorization": "Bearer " + self.tokens[role]} if role else {}
        if data and "version" in data:
            headers["Idempotency-Key"] = uuid4().hex
        with self.client.request(
            method,
            path,
            name=name,
            json=data,
            headers=headers,
            catch_response=True,
            timeout=10,
            allow_redirects=False,
        ) as response:
            if response.status_code != expected:
                response.failure(f"HTTP {response.status_code}")
            else:
                try:
                    body = response.json()
                    if state and body["status"] != state:
                        raise ValueError
                    if name == "menu" and not body:
                        raise ValueError
                    return body
                except (KeyError, TypeError, ValueError):
                    response.failure("Unexpected response")
        raise StopUser()


class Menu(Cafe):
    weight = 3

    @task
    def read(self):
        self.call("GET", "/api/menu/dishes", "menu")


class Service(Cafe):
    weight = 1
    shift = None

    def on_start(self):
        super().on_start()
        self.shift = self.call("POST", "/api/shifts", "open shift", expected=201)["id"]

    @task
    def order(self):
        draft = self.call(
            "POST",
            "/api/orders",
            "draft",
            {"kind": "takeaway", "items": [{"dish_id": 1, "quantity": 1}]},
            201,
            "draft",
        )
        key = draft["id"]
        item = draft["items"][0]["id"]
        order = self.call(
            "POST",
            f"/api/orders/{key}/confirm",
            "confirm",
            {"version": draft["version"]},
            state="confirmed",
        )
        for action, state in (("start", "cooking"), ("finish", "ready")):
            order = self.call(
                "POST",
                f"/api/kitchen/{key}/work",
                action,
                {"version": order["version"], "action": action, "item_id": item},
                state=state,
                role="cook",
            )
        self.call(
            "POST",
            f"/api/kitchen/{key}/complete",
            "complete",
            {"version": order["version"]},
            state="completed",
        )

    def on_stop(self):
        if self.shift:
            self.call("POST", f"/api/shifts/{self.shift}/close", "close shift")
