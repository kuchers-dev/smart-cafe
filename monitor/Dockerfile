FROM python:3.14-slim

WORKDIR /service

COPY pyproject.toml .
COPY app app

RUN python -m pip install --no-cache-dir . prometheus-client==0.23.1 opentelemetry-exporter-otlp-proto-http==1.39.1

COPY alembic.ini .
COPY migrations migrations

USER 10001