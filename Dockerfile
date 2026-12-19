FROM python:3.14-slim

WORKDIR /service

COPY pyproject.toml .

COPY app app

RUN python -m pip install --no-cache-dir .

COPY alembic.ini .

COPY migrations migrations

USER 10001

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0"]