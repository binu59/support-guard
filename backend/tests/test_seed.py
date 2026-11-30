from sqlalchemy import func, select

from app.db.models import Customer, Order, OrderItem, OrderStatus


def test_seed_creates_expected_catalog(seeded_session) -> None:
    customers = seeded_session.scalars(select(Customer)).all()
    orders = seeded_session.scalars(select(Order)).all()
    items = seeded_session.scalars(select(OrderItem)).all()

    assert len(customers) == 5
    assert len(orders) == 9
    assert len(items) == 9
    emails = {c.email for c in customers}
    assert emails == {
        "alice@example.com",
        "bob@example.com",
        "carol@example.com",
        "dave@example.com",
        "eve@example.com",
    }


def test_seed_covers_status_matrix_for_later_eval(seeded_session) -> None:
    statuses = set(seeded_session.scalars(select(Order.status)).all())
    assert statuses >= {
        OrderStatus.PENDING.value,
        OrderStatus.PROCESSING.value,
        OrderStatus.SHIPPED.value,
        OrderStatus.DELIVERED.value,
        OrderStatus.CANCELLED.value,
    }

    alice_orders = seeded_session.scalars(
        select(Order).join(Customer).where(Customer.email == "alice@example.com")
    ).all()
    by_number = {o.order_number: o for o in alice_orders}
    assert by_number["SG-1001"].status == OrderStatus.PROCESSING.value
    assert by_number["SG-1002"].delivered_at is not None
    assert by_number["SG-1003"].delivered_at is not None


def test_final_sale_sku_present(seeded_session) -> None:
    sku = seeded_session.scalar(select(OrderItem.sku).where(OrderItem.sku.startswith("FS-")))
    assert sku == "FS-POSTER-01"


def test_each_order_has_at_least_one_item(seeded_session) -> None:
    counts = seeded_session.execute(
        select(Order.order_number, func.count(OrderItem.id))
        .join(OrderItem)
        .group_by(Order.order_number)
    ).all()
    assert all(count >= 1 for _, count in counts)
    assert len(counts) == 9
