"""Endpoints de salud (`/health` y `/ready`) para monitoreo y Dokploy."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_db_manager
from app.db.session import DatabaseManager

router = APIRouter(tags=["Health"])


@router.get("/", summary="Root info")
async def root() -> dict[str, str]:
    """Endpoint raíz informativo para evitar 404 en proxies o navegadores."""
    return {"service": "ComercIA", "status": "running"}


@router.get("/health", summary="Liveness check")
async def health() -> dict[str, str]:
    """Confirma que el proceso FastAPI está levantado y respondiendo."""
    return {"status": "ok"}


@router.get("/ready", summary="Readiness check (incluye PostgreSQL)")
async def ready(db_manager: DatabaseManager = Depends(get_db_manager)) -> dict[str, str]:
    """Verifica que la base de datos esté accesible antes de recibir tráfico."""
    is_db_ok = await db_manager.healthcheck()
    if not is_db_ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Base de datos PostgreSQL no disponible.",
        )
    return {"status": "ready", "database": "connected"}
