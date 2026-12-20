import unittest
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from app.main import create_app


class AppTests(unittest.IsolatedAsyncioTestCase):
    @patch("app.db.Resources.ready", return_value=True)
    async def test_probes(
        self,
        probe: unittest.mock.AsyncMock,
    ) -> None:
        app = create_app()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/ready")

            self.assertEqual(
                response.status_code,
                503,
            )

            async with app.router.lifespan_context(app):
                health_response = await client.get("/health")

                self.assertEqual(
                    health_response.status_code,
                    200,
                )

                self.assertEqual(
                    health_response.json(),
                    {"status": "ok"},
                )

                ready_response = await client.get("/ready")

                self.assertEqual(
                    ready_response.status_code,
                    200,
                )

                self.assertEqual(
                    ready_response.json(),
                    {"status": "ready"},
                )

                probe.return_value = False

                unavailable_response = await client.get("/ready")

                self.assertEqual(
                    unavailable_response.status_code,
                    503,
                )

            response = await client.get("/ready")

            self.assertEqual(
                response.status_code,
                503,
            )

    def test_settings(self) -> None:
        with patch.dict(
            "os.environ",
            CAFE_APP_NAME="Test Cafe",
        ):
            app = create_app()

            self.assertEqual(
                app.title,
                "Test Cafe",
            )

    async def test_errors(self) -> None:
        app = create_app()

        @app.get("/example")
        async def example(number: int) -> None:
            raise RuntimeError("private detail")

        transport = ASGITransport(
            app=app,
            raise_app_exceptions=False,
        )

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            not_found_response = await client.get("/missing")

            self.assertEqual(
                not_found_response.status_code,
                404,
            )

            validation_response = await client.get("/example")

            self.assertEqual(
                validation_response.status_code,
                422,
            )

            error_response = await client.get(
                "/example?number=1",
            )

            self.assertEqual(
                error_response.status_code,
                500,
            )

            self.assertEqual(
                error_response.json(),
                {"error": "Internal server error"},
            )
