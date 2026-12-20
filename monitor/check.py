import json
import unittest

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from prometheus_client import generate_latest
from starlette.responses import Response

from monitor.run import Observe, probe, up


class Checks(unittest.IsolatedAsyncioTestCase):
    async def test_trace(self):
        provider = TracerProvider(sampler=ALWAYS_ON)
        self.addCleanup(provider.shutdown)
        store = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(store))
        messages = []

        async def send(message):
            messages.append(message)

        async def endpoint(scope, receive, output):
            await Response(status_code=503, headers={"X-Request-ID": "abc"})(scope, receive, output)

        scope = dict(type="http", method="GET", path="/private123", query_string=b"q=private123")
        with self.assertLogs("app.http") as logs:
            await Observe(endpoint, provider.get_tracer("test"))(scope, None, send)
        (span,) = store.get_finished_spans()
        tid = span.context.trace_id
        self.assertEqual(dict(messages[0]["headers"])[b"x-trace-id"].decode(), f"{tid:032x}")
        data = json.loads(logs.records[0].getMessage())
        self.assertEqual(data["trace_id"], f"{tid:032x}")
        self.assertEqual(data["request_id"], "abc")
        self.assertFalse(span.status.is_ok)
        self.assertNotIn("private123", str(data) + span.to_json() + generate_latest().decode())

    async def test_recovery(self):
        async def fail():
            raise TimeoutError

        async def ok():
            return True

        for check, expected in [(fail, 0), (ok, 1)]:
            await probe("test", check)
            self.assertEqual(up.labels("test").collect()[0].samples[0].value, expected)


if __name__ == "__main__":
    unittest.main()
