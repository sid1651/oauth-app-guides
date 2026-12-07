FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# playwright's bundled Node needs libatomic1, which the slim image lacks
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && uv sync --frozen --no-dev --no-install-project --extra browser \
    && /srv/.venv/bin/playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*
COPY app ./app
COPY verification ./verification
COPY VERIFICATION.md ./
# run as an unprivileged user (Hugging Face Spaces require UID 1000); the library lives in a folder it can write
RUN useradd -m -u 1000 app && mkdir -p /srv/data && chown -R app /srv/data
USER app
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HOME=/home/app
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
