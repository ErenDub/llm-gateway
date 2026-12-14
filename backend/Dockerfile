FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    TIKTOKEN_CACHE_DIR=/app/.tiktoken-cache

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

# Install dependencies first so this layer is cached until the lockfile changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Download the tokenizer now, so that production never fetches it at runtime.
RUN .venv/bin/python -c "import tiktoken; tiktoken.get_encoding('o200k_base')" \
    && chown -R app:app "$TIKTOKEN_CACHE_DIR"

COPY --chown=app:app . .

ENV PATH="/app/.venv/bin:$PATH"

# Ensure the entrypoint is executable even if the build context lost the mode bit.
RUN chmod +x scripts/start.sh

USER app

EXPOSE 8000

CMD ["./scripts/start.sh"]
