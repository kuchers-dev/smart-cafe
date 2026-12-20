FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng util-linux && rm -rf /var/lib/apt/lists/*

WORKDIR /service

COPY pyproject.toml .
COPY app app

RUN python -m pip install --no-cache-dir . prometheus-client==0.23.1 opentelemetry-exporter-otlp-proto-http==1.39.1

COPY alembic.ini .
COPY migrations migrations

USER 10001