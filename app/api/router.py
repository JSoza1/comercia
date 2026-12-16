"""Registro central de routers de la aplicación FastAPI."""

from fastapi import APIRouter

from app.api.routes import health, insights, knowledge, leads, waha

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(waha.router)
api_router.include_router(knowledge.router)
api_router.include_router(insights.router)
api_router.include_router(leads.router)
