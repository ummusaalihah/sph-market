FROM ghcr.io/astral-sh/uv:0.13.15 AS uv
FROM python:3.14-slim

COPY --from=uv /uv /uvx /bin/

# Receipt rendering requires DejaVu Sans in the slim runtime.
RUN apt-get update \
  && apt-get install -y --no-install-recommends fonts-dejavu-core \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/backend

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts
COPY start.sh ./start.sh

RUN groupadd --system app \
  && useradd --system --gid app app \
  && chmod +x start.sh \
  && chown -R app:app /srv/backend

USER app

ENV PATH="/srv/backend/.venv/bin:$PATH" \
  PYTHONUNBUFFERED=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)" || exit 1

CMD ["./start.sh"]