# ==============================================================================
# Dockerfile multi-stage optimizado para producción (Dokploy)
# - Instala SOLO dependencias de producción (`uv sync --no-dev`).
# - Ejecuta la aplicación bajo un usuario no-root (`appuser`).
# - Usa 1 solo worker de uvicorn (async) para mantener coherente el MessageDebouncer.
# ==============================================================================

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Instalamos primero las dependencias para aprovechar la caché de capas de Docker
COPY pyproject.toml ./
RUN uv sync --no-dev --no-install-project

COPY app ./app
RUN uv sync --no-dev


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Usuario sin privilegios para endurecer el contenedor en producción
RUN groupadd --system appgroup && useradd --system --gid appgroup appuser

COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv
COPY --from=builder --chown=appuser:appgroup /app/app /app/app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
