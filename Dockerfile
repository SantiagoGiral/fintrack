FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system fintrack \
    && useradd --system --gid fintrack --create-home fintrack

COPY requirements.txt pyproject.toml alembic.ini ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY fintrack ./fintrack
COPY migrations ./migrations
COPY docs ./docs

RUN mkdir -p /app/data/receipts && chown -R fintrack:fintrack /app

USER fintrack

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8001/api/v1/health || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn fintrack.api.main:app --host 0.0.0.0 --port 8001"]
