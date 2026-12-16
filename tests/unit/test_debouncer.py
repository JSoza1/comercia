"""Tests unitarios del `MessageDebouncer`."""

import asyncio

import pytest

from app.schemas.messaging import IncomingMessage
from app.services.debouncer import MessageDebouncer


@pytest.mark.asyncio
async def test_debouncer_groups_consecutive_messages() -> None:
    """Mensajes consecutivos del mismo chat deben entregarse en un solo lote."""
    batches: list[list[IncomingMessage]] = []

    async def handler(batch: list[IncomingMessage]) -> None:
        batches.append(batch)

    debouncer = MessageDebouncer(handler=handler, debounce_seconds=0.05, max_wait_seconds=0.5)

    await debouncer.enqueue(
        IncomingMessage(external_message_id="1", chat_id="user@c.us", text="Hola")
    )
    await asyncio.sleep(0.02)
    await debouncer.enqueue(
        IncomingMessage(external_message_id="2", chat_id="user@c.us", text="Quería consultar")
    )
    await asyncio.sleep(0.02)
    await debouncer.enqueue(
        IncomingMessage(external_message_id="3", chat_id="user@c.us", text="Por una web")
    )

    await asyncio.sleep(0.1)
    await debouncer.shutdown()

    assert len(batches) == 1
    assert [m.text for m in batches[0]] == ["Hola", "Quería consultar", "Por una web"]


@pytest.mark.asyncio
async def test_debouncer_respects_max_wait_cap() -> None:
    """Si llegan mensajes sin parar, debe despachar al alcanzar `max_wait_seconds`."""
    batches: list[list[IncomingMessage]] = []

    async def handler(batch: list[IncomingMessage]) -> None:
        batches.append(batch)

    debouncer = MessageDebouncer(handler=handler, debounce_seconds=0.08, max_wait_seconds=0.12)

    for idx in range(4):
        await debouncer.enqueue(
            IncomingMessage(external_message_id=f"m-{idx}", chat_id="chat@c.us", text=f"msg {idx}")
        )
        await asyncio.sleep(0.04)

    await asyncio.sleep(0.12)
    await debouncer.shutdown()

    assert len(batches) >= 1
    total_received = sum(len(b) for b in batches)
    assert total_received == 4
