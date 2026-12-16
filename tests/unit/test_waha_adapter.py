"""Tests unitarios del adaptador de eventos de WAHA."""

from app.channels.waha.adapter import parse_waha_event
from app.channels.waha.schemas import WahaWebhookEvent


def test_parse_valid_private_message() -> None:
    """Debe convertir un mensaje privado válido en `IncomingMessage`."""
    event = WahaWebhookEvent(
        event="message",
        session="default",
        payload={
            "id": "wamid-001",
            "from": "5491112345678@c.us",
            "body": "  Hola, quiero consultar precios  ",
            "fromMe": False,
            "_data": {"notifyName": "Lucas"},
        },
    )
    msg = parse_waha_event(event)
    assert msg is not None
    assert msg.external_message_id == "wamid-001"
    assert msg.chat_id == "5491112345678@c.us"
    assert msg.text == "Hola, quiero consultar precios"
    assert msg.sender_name == "Lucas"


def test_ignore_self_messages() -> None:
    """Debe ignorar mensajes enviados por la propia cuenta (`fromMe=True`)."""
    event = WahaWebhookEvent(
        event="message",
        payload={
            "id": "wamid-002",
            "from": "5491112345678@c.us",
            "body": "Respuesta manual del dueño",
            "fromMe": True,
        },
    )
    assert parse_waha_event(event) is None


def test_ignore_group_and_broadcast_messages() -> None:
    """Debe ignorar mensajes provenientes de grupos o estados."""
    group_event = WahaWebhookEvent(
        event="message",
        payload={
            "id": "wamid-003",
            "from": "120363000000000000@g.us",
            "body": "Hola grupo",
            "fromMe": False,
        },
    )
    broadcast_event = WahaWebhookEvent(
        event="message",
        payload={
            "id": "wamid-004",
            "from": "status@broadcast",
            "body": "Estado",
            "fromMe": False,
        },
    )
    assert parse_waha_event(group_event) is None
    assert parse_waha_event(broadcast_event) is None


def test_ignore_non_message_events_and_empty_body() -> None:
    """Debe ignorar eventos distintos a `message` y mensajes sin texto."""
    ack_event = WahaWebhookEvent(event="message.ack", payload={"id": "x"})
    empty_event = WahaWebhookEvent(
        event="message",
        payload={
            "id": "wamid-005",
            "from": "5491112345678@c.us",
            "body": "   ",
            "hasMedia": True,
        },
    )
    assert parse_waha_event(ack_event) is None
    assert parse_waha_event(empty_event) is None
