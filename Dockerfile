FROM python:3.14-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-rus \
    tesseract-ocr-eng \
    util-linux \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /service

COPY pyproject.toml .

COPY app app

RUN python -m pip install --no-cache-dir . \
    && python -m pip check \
    && python -m pip uninstall -y pip

COPY alembic.ini .

COPY migrations migrations

USER 10001

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0"]