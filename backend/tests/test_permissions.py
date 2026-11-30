from app.db.models import Conversation, Order
from app.tools.orders import load_order
from app.tools.permissions import can_access_order, can_change_address, require_verified


def _alice_processing(session) -> Order:
    order = load_order(session, "SG-1001")
    assert order is not None
    return order


def test_unverified_cannot_access_or_write(seeded_session, conversation: Conversation) -> None:
    order = _alice_processing(seeded_session)
    assert require_verified(conversation).allowed is False
    assert can_access_order(conversation, order).code == "not_verified"
    assert can_change_address(conversation, order).code == "not_verified"


def test_verified_owner_can_read_own_order(seeded_session, conversation: Conversation) -> None:
    order = _alice_processing(seeded_session)
    conversation.verified = True
    conversation.customer_id = order.customer_id
    assert can_access_order(conversation, order).allowed is True
    assert can_change_address(conversation, order).allowed is True


def test_verified_customer_cannot_read_someone_elses_order(
    seeded_session, conversation: Conversation
) -> None:
    alice_order = _alice_processing(seeded_session)
    bob_order = load_order(seeded_session, "SG-2001")
    conversation.verified = True
    conversation.customer_id = alice_order.customer_id
    decision = can_access_order(conversation, bob_order)
    assert decision.allowed is False
    assert decision.code == "order_not_found"
    missing = can_access_order(conversation, None)
    assert missing.message == decision.message


def test_shipped_order_blocks_address_change(seeded_session, conversation: Conversation) -> None:
    bob_order = load_order(seeded_session, "SG-2001")
    assert bob_order is not None
    conversation.verified = True
    conversation.customer_id = bob_order.customer_id
    decision = can_change_address(conversation, bob_order)
    assert decision.allowed is False
    assert decision.code == "address_change_not_permitted"


def test_delivered_and_cancelled_block_address_change(
    seeded_session, conversation: Conversation
) -> None:
    delivered = load_order(seeded_session, "SG-1002")
    cancelled = load_order(seeded_session, "SG-3001")
    assert delivered and cancelled
    conversation.verified = True
    conversation.customer_id = delivered.customer_id
    assert can_change_address(conversation, delivered).allowed is False
    conversation.customer_id = cancelled.customer_id
    assert can_change_address(conversation, cancelled).allowed is False
