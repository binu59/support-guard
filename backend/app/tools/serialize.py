from __future__ import annotations

from datetime import datetime

from app.db.models import Order, OrderItem


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def serialize_item(item: OrderItem) -> dict:
    return {
        "sku": item.sku,
        "name": item.name,
        "quantity": item.quantity,
        "unit_price_cents": item.unit_price_cents,
        "return_window_days": item.return_window_days,
        "final_sale": item.sku.upper().startswith("FS-"),
    }


def serialize_order(order: Order, *, include_address: bool = True) -> dict:
    payload = {
        "order_number": order.order_number,
        "status": order.status,
        "ordered_at": _iso(order.ordered_at),
        "shipped_at": _iso(order.shipped_at),
        "delivered_at": _iso(order.delivered_at),
        "items": [serialize_item(item) for item in order.items],
    }
    if include_address:
        payload["shipping_address"] = order.shipping_address
    return payload
