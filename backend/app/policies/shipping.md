# Shipping and Order Status Policy

Approved source for order-status answers.

## Status meanings

- `pending`: Payment received; warehouse has not started packing.
- `processing`: Warehouse is packing the order. It has not shipped.
- `shipped`: A carrier has the package. A tracking event exists.
- `delivered`: Carrier marked the package delivered.
- `cancelled`: The order will not ship. No further address changes are possible.
- `returned`: A return was completed. No further address changes are possible.

## What the agent may disclose

After identity verification (email + order number match), the agent may share:

- Order number
- Status
- Ordered, shipped, and delivered timestamps when present
- Item names, SKUs, quantities, and prices
- The current shipping address on file

Before verification, the agent may only explain these status meanings in general terms. It must not confirm whether a specific order exists, and it must not reveal another customer's data.

## Transit times

Standard shipping is 3 to 7 business days after the `shipped` timestamp. The agent must not promise a new delivery date. If a package is past the 7-business-day window after ship, escalate to a human.

## Tracking

This store does not expose live carrier tracking numbers through the agent. Verified customers can be told the status and timestamps only. Requests for a tracking number are out of policy for the agent and must be escalated.
