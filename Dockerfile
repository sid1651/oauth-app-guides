FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN uv sync --frozen --no-dev --no-install-project --extra browser \
    && /srv/.venv/bin/playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*
COPY app ./app
COPY verification ./verification
COPY VERIFICATION.md ./
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}
