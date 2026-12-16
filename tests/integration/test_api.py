"""Tests de integración de rutas FastAPI (health, seguridad admin y webhook WAHA)."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.rag.vectorstore import StoredVectorRecord
from app.schemas.messaging import IncomingMessage


class _FakeDBManager:
    async def healthcheck(self) -> bool:
        return True


class _FakeDebouncer:
    def __init__(self) -> None:
        self.enqueued: list[IncomingMessage] = []

    async def enqueue(self, message: IncomingMessage) -> None:
        self.enqueued.append(message)


class _FakeVectorStore:
    def __init__(self) -> None:
        self.docs: dict[str, StoredVectorRecord] = {}

    async def upsert_knowledge(
        self,
        *,
        doc_id: str,
        title: str,
        content: str,
        category: str = "general",
        extra_metadata: dict[str, Any] | None = None,
    ) -> StoredVectorRecord:
        record = StoredVectorRecord(
            id=doc_id,
            content=content,
            metadata={"title": title, "category": category, **(extra_metadata or {})},
        )
        self.docs[doc_id] = record
        return record

    async def list_knowledge(self, limit: int = 100) -> list[StoredVectorRecord]:
        return list(self.docs.values())[:limit]

    async def delete_knowledge(self, doc_id: str) -> None:
        self.docs.pop(doc_id, None)


def _build_test_app() -> tuple[FastAPI, _FakeDebouncer, _FakeVectorStore]:
    """Arma una app FastAPI sin depender de Postgres ni NVIDIA reales."""
    app = FastAPI()
    app.include_router(api_router)

    test_settings = Settings(
        admin_api_key="super-secret-admin",
        waha_webhook_secret="webhook-secret",
    )
    app.dependency_overrides[get_settings] = lambda: test_settings

    debouncer = _FakeDebouncer()
    vector_store = _FakeVectorStore()
    app.state.db_manager = _FakeDBManager()
    app.state.debouncer = debouncer
    app.state.vector_store = vector_store
    return app, debouncer, vector_store


def test_health_and_ready_endpoints() -> None:
    """Los endpoints de salud deben responder 200 OK."""
    app, _, _ = _build_test_app()
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/ready").json() == {"status": "ready", "database": "connected"}


def test_waha_webhook_enforces_secret_and_enqueues() -> None:
    """El webhook debe rechazar secretos inválidos y encolar mensajes válidos."""
    app, debouncer, _ = _build_test_app()
    client = TestClient(app)

    payload = {
        "event": "message",
        "session": "default",
        "payload": {
            "id": "msg-123",
            "from": "5491199999999@c.us",
            "body": "Hola, quiero info",
            "fromMe": False,
        },
    }

    unauthorized = client.post("/webhooks/waha", json=payload)
    assert unauthorized.status_code == 401

    ok = client.post(
        "/webhooks/waha",
        json=payload,
        headers={"X-Webhook-Secret": "webhook-secret"},
    )
    assert ok.status_code == 200
    assert ok.json() == {"status": "accepted"}
    assert len(debouncer.enqueued) == 1
    assert debouncer.enqueued[0].text == "Hola, quiero info"


def test_admin_knowledge_crud_requires_api_key() -> None:
    """Los endpoints `/admin/knowledge` deben exigir `X-API-Key` y operar CRUD."""
    app, _, _ = _build_test_app()
    client = TestClient(app)

    assert client.get("/admin/knowledge").status_code == 401

    headers = {"X-API-Key": "super-secret-admin"}
    created = client.post(
        "/admin/knowledge",
        headers=headers,
        json={
            "doc_id": "landing_page",
            "title": "Landing Page",
            "content": "Plan base de landing page con hasta 5 secciones.",
            "category": "services",
        },
    )
    assert created.status_code == 200
    assert created.json()["id"] == "landing_page"

    listed = client.get("/admin/knowledge", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    deleted = client.delete("/admin/knowledge/landing_page", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/admin/knowledge", headers=headers).json() == []
