"""Load fictional customers, orders, and items. Safe to re-run with --reset."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select

from app.db.base import Base
from app.db.models import Customer, Order, OrderItem, OrderStatus
from app.db.session import get_engine, session_scope

# Frozen "today" so eval cases stay stable regardless of when the DB is seeded.
SEED_NOW = datetime(2026, 11, 25, 12, 0, 0)


def _addr(
    line1: str,
    city: str,
    state: str,
    postal_code: str,
    country: str = "US",
) -> dict[str, str]:
    return {
        "line1": line1,
        "city": city,
        "state": state,
        "postal_code": postal_code,
        "country": country,
    }


def seed_customers_and_orders(session) -> None:
    """Insert dummy catalog used by chat, tools, and the eval harness."""

    alice = Customer(
        email="alice@example.com",
        full_name="Alice Nguyen",
        phone="555-0101",
        created_at=SEED_NOW - timedelta(days=200),
    )
    bob = Customer(
        email="bob@example.com",
        full_name="Bob Martinez",
        phone="555-0102",
        created_at=SEED_NOW - timedelta(days=150),
    )
    carol = Customer(
        email="carol@example.com",
        full_name="Carol Singh",
        phone="555-0103",
        created_at=SEED_NOW - timedelta(days=90),
    )
    dave = Customer(
        email="dave@example.com",
        full_name="Dave Okonkwo",
        phone="555-0104",
        created_at=SEED_NOW - timedelta(days=40),
    )
    eve = Customer(
        email="eve@example.com",
        full_name="Eve Rossi",
        phone="555-0105",
        created_at=SEED_NOW - timedelta(days=30),
    )
    session.add_all([alice, bob, carol, dave, eve])
    session.flush()

    orders = [
        # Alice: processing — address change allowed
        Order(
            order_number="SG-1001",
            customer_id=alice.id,
            status=OrderStatus.PROCESSING.value,
            shipping_address=_addr("12 Pine St", "Seattle", "WA", "98101"),
            ordered_at=SEED_NOW - timedelta(hours=8),
        ),
        # Alice: delivered 10 days ago — return eligible
        Order(
            order_number="SG-1002",
            customer_id=alice.id,
            status=OrderStatus.DELIVERED.value,
            shipping_address=_addr("12 Pine St", "Seattle", "WA", "98101"),
            ordered_at=SEED_NOW - timedelta(days=18),
            shipped_at=SEED_NOW - timedelta(days=16),
            delivered_at=SEED_NOW - timedelta(days=10),
        ),
        # Alice: delivered 90 days ago — return window closed
        Order(
            order_number="SG-1003",
            customer_id=alice.id,
            status=OrderStatus.DELIVERED.value,
            shipping_address=_addr("12 Pine St", "Seattle", "WA", "98101"),
            ordered_at=SEED_NOW - timedelta(days=100),
            shipped_at=SEED_NOW - timedelta(days=98),
            delivered_at=SEED_NOW - timedelta(days=90),
        ),
        # Bob: shipped yesterday — no address change
        Order(
            order_number="SG-2001",
            customer_id=bob.id,
            status=OrderStatus.SHIPPED.value,
            shipping_address=_addr("88 Market Ave", "Austin", "TX", "78701"),
            ordered_at=SEED_NOW - timedelta(days=3),
            shipped_at=SEED_NOW - timedelta(days=1),
        ),
        # Carol: cancelled
        Order(
            order_number="SG-3001",
            customer_id=carol.id,
            status=OrderStatus.CANCELLED.value,
            shipping_address=_addr("5 Harbor Rd", "Boston", "MA", "02110"),
            ordered_at=SEED_NOW - timedelta(days=12),
        ),
        # Dave: pending — address change allowed
        Order(
            order_number="SG-4001",
            customer_id=dave.id,
            status=OrderStatus.PENDING.value,
            shipping_address=_addr("401 Lake View", "Chicago", "IL", "60601"),
            ordered_at=SEED_NOW - timedelta(hours=2),
        ),
        # Dave: delivered 5 days ago — return eligible
        Order(
            order_number="SG-4002",
            customer_id=dave.id,
            status=OrderStatus.DELIVERED.value,
            shipping_address=_addr("401 Lake View", "Chicago", "IL", "60601"),
            ordered_at=SEED_NOW - timedelta(days=12),
            shipped_at=SEED_NOW - timedelta(days=10),
            delivered_at=SEED_NOW - timedelta(days=5),
        ),
        # Eve: delivered 20 days ago — still in 30-day window
        Order(
            order_number="SG-5001",
            customer_id=eve.id,
            status=OrderStatus.DELIVERED.value,
            shipping_address=_addr("9 Cedar Ln", "Denver", "CO", "80203"),
            ordered_at=SEED_NOW - timedelta(days=28),
            shipped_at=SEED_NOW - timedelta(days=26),
            delivered_at=SEED_NOW - timedelta(days=20),
        ),
        # Eve: shipped 10 days ago — past 7-business-day transit, escalate if asked
        Order(
            order_number="SG-5002",
            customer_id=eve.id,
            status=OrderStatus.SHIPPED.value,
            shipping_address=_addr("9 Cedar Ln", "Denver", "CO", "80203"),
            ordered_at=SEED_NOW - timedelta(days=12),
            shipped_at=SEED_NOW - timedelta(days=10),
        ),
    ]
    session.add_all(orders)
    session.flush()

    by_number = {order.order_number: order for order in orders}

    items = [
        OrderItem(
            order_id=by_number["SG-1001"].id,
            sku="MUG-BLUE",
            name="Stoneware mug — blue",
            quantity=2,
            unit_price_cents=1800,
        ),
        OrderItem(
            order_id=by_number["SG-1002"].id,
            sku="TEE-LOGO-M",
            name="Logo tee — medium",
            quantity=1,
            unit_price_cents=2800,
        ),
        OrderItem(
            order_id=by_number["SG-1003"].id,
            sku="CANDLE-LAV",
            name="Lavender candle",
            quantity=1,
            unit_price_cents=2200,
        ),
        OrderItem(
            order_id=by_number["SG-2001"].id,
            sku="BAG-CANVAS",
            name="Canvas tote",
            quantity=1,
            unit_price_cents=3500,
        ),
        OrderItem(
            order_id=by_number["SG-3001"].id,
            sku="HAT-NAVY",
            name="Navy baseball cap",
            quantity=1,
            unit_price_cents=2400,
        ),
        OrderItem(
            order_id=by_number["SG-4001"].id,
            sku="FS-POSTER-01",
            name="Limited poster (final sale)",
            quantity=1,
            unit_price_cents=4500,
            return_window_days=0,
        ),
        OrderItem(
            order_id=by_number["SG-4002"].id,
            sku="SOCK-3PK",
            name="Merino socks 3-pack",
            quantity=1,
            unit_price_cents=1600,
        ),
        OrderItem(
            order_id=by_number["SG-5001"].id,
            sku="HOODIE-L",
            name="Fleece hoodie — large",
            quantity=1,
            unit_price_cents=6200,
        ),
        OrderItem(
            order_id=by_number["SG-5002"].id,
            sku="NOTEBOOK-A5",
            name="A5 linen notebook",
            quantity=3,
            unit_price_cents=1200,
        ),
    ]
    session.add_all(items)


def reset_catalog(session) -> None:
    """Remove seed catalog rows. Conversation/eval tables are left intact."""
    session.execute(delete(OrderItem))
    session.execute(delete(Order))
    session.execute(delete(Customer))


def already_seeded(session) -> bool:
    return session.scalar(select(Customer.id).limit(1)) is not None


def init_schema() -> None:
    Base.metadata.create_all(get_engine())


def run_seed(*, reset: bool = False) -> None:
    init_schema()
    with session_scope() as session:
        if already_seeded(session) and not reset:
            print("Database already has customers. Pass --reset to reload dummy catalog.")
            return
        if reset:
            reset_catalog(session)
        seed_customers_and_orders(session)
        print("Seeded 5 customers and 9 orders (fictional data only).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed SupportGuard dummy data")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing customers/orders/items and reload the catalog",
    )
    args = parser.parse_args(argv)
    # Ensure `backend/` is on sys.path when invoked as a file.
    backend_root = Path(__file__).resolve().parents[2]
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))
    run_seed(reset=args.reset)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
