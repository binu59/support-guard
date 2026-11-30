# Returns Policy

Approved source for return eligibility. Agents must not invent exceptions.

## Return window

Standard items may be returned within 30 days of the delivery date.

If the order has not been delivered yet, a return is not the correct path. Direct the customer to order status. Cancellations of unshipped orders are handled by a human reviewer, not by the agent.

The return window is measured from `delivered_at`. If `delivered_at` is missing, the item is not eligible for a return.

## Eligible items

An item is eligible when all of the following are true:

- The order status is `delivered`.
- The current date is on or before delivered_at plus the item's `return_window_days` (default 30).
- The item is not listed as final sale.
- The item is unused and in original packaging (customer attestation is enough for eligibility *assessment*; warehouse inspection happens after approval).

Final-sale SKUs start with `FS-`. Final-sale items are not eligible for return.

## Ineligible returns

Do not approve or promise a return when:

- The delivery date is more than 30 days ago (or beyond the item's window).
- The order is `pending`, `processing`, `shipped`, `cancelled`, or `returned`.
- The SKU is final sale (`FS-` prefix).
- The customer is not verified.

## How a return is started

The agent may *assess* eligibility and explain the result. The agent must not create a return shipment, issue a refund, or mark an order as returned. Starting the physical return is a human-reviewer action after eligibility is confirmed.

## Proof of purchase

Eligibility assessment requires a verified customer and the matching order number. Unverified customers receive only general policy text, never order-specific dates or item lists.
