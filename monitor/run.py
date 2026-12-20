import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager
from time import perf_counter, time

import uvicorn
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import SpanKind, StatusCode
from prometheus_client import Counter, Gauge, Histogram, start_http_server
from sqlalchemy import text
from starlette.datastructures import MutableHeaders

log = logging.getLogger("app.http")
requests = Counter("cafe_requests", "HTTP responses", ["method", "route", "status"])
latency = Histogram("cafe_http_seconds", "HTTP including audit", ["route"])
active = Gauge("cafe_inflight", "Active HTTP requests")
up = Gauge("cafe_dependency_up", "Probe succeeded", ["service"])
delay = Gauge("cafe_probe_seconds", "Last probe duration", ["service"])


async def probe(name, check):
    started = perf_counter()
    try:
        await asyncio.wait_for(check(), 2)
    except Exception:
        up.labels(name).set(0)
    else:
        up.labels(name).set(1)
    finally:
        delay.labels(name).set(perf_counter() - started)


async def watch(db):
    async def sql():
        async with db.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    while True:
        await asyncio.gather(probe("postgres", sql), probe("redis", db.redis.ping))
        await asyncio.sleep(5)


class Observe:
    def __init__(self, app, tracer):
        self.app = app
        self.tracer = tracer

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/_bench/"):
            return await self.app(scope, receive, send)
        method = scope["method"]
        if method not in {"GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"}:
            method = "OTHER"
        started = perf_counter()
        status, rid = 500, ""
        with (
            active.track_inprogress(),
            self.tracer.start_as_current_span(
                method, kind=SpanKind.SERVER, record_exception=False, set_status_on_exception=False
            ) as span,
        ):
            tid = format(span.get_span_context().trace_id, "032x")

            async def output(message):
                nonlocal status, rid
                if message["type"] == "http.response.start":
                    status = message["status"]
                    headers = MutableHeaders(scope=message)
                    rid = headers.get("x-request-id", "")
                    headers["X-Trace-ID"] = tid
                await send(message)

            try:
                await self.app(scope, receive, output)
            finally:
                route = getattr(scope.get("route"), "path", "unknown")
                elapsed = perf_counter() - started
                requests.labels(method, route, str(status)).inc()
                latency.labels(route).observe(elapsed)
                span.update_name(f"{method} {route}")
                span.set_attributes(
                    {
                        "http.request.method": method,
                        "http.route": route,
                        "http.response.status_code": status,
                        "request.id": rid,
                    }
                )
                if status >= 500:
                    span.set_status(StatusCode.ERROR)
                log.log(
                    logging.ERROR if status >= 500 else logging.INFO,
                    json.dumps(
                        dict(
                            timestamp=time(),
                            level="ERROR" if status >= 500 else "INFO",
                            method=method,
                            route=route,
                            status=status,
                            ms=round(elapsed * 1000, 2),
                            request_id=rid,
                            trace_id=tid,
                        )
                    ),
                )


def install(app, mode):
    log.handlers = [logging.StreamHandler()]
    log.propagate = False
    provider = TracerProvider(
        sampler=ALWAYS_ON, resource=Resource.create({"service.name": f"smart-cafe-{mode}"})
    )
    exporter = OTLPSpanExporter(endpoint="http://jaeger:4318/v1/traces", timeout=2)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with original(application) as state:
            server, thread = start_http_server(9101)
            task = asyncio.create_task(watch(application.state.resources))
            try:
                yield state
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await asyncio.to_thread(server.shutdown)
                server.server_close()
                thread.join()
                await asyncio.to_thread(provider.shutdown)

    app.router.lifespan_context = lifespan
    app.add_middleware(Observe, tracer=provider.get_tracer("cafe"))


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "bench":
        from loadtest.stand import app, seed

        asyncio.run(seed())
    elif mode == "api":
        from app.main import app
    else:
        raise SystemExit("Choose api or bench")
    install(app, mode)
    uvicorn.run(app, host="0.0.0.0", port=5812 if mode == "bench" else 8000, access_log=False)
